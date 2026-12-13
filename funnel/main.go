// inkproof-funnel is an optional, isolated Tailscale node for one InkProof relay.
// The parent owns pairing, the SQLite inbox and the lifetime of this process.
package main

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"golang.org/x/time/rate"
	"tailscale.com/ipn"
	"tailscale.com/tsnet"
)

var loginURL = regexp.MustCompile("https://login[.]tailscale[.]com/[^[:space:]]+")

// Only relay official interactive enrollment URLs to the local console. No
// request logging, diagnostic dumps, manuscript text or browser credentials.
func prompts() func(string, ...any) {
	var mu sync.Mutex
	var last string
	return func(format string, args ...any) {
		link := loginURL.FindString(fmt.Sprintf(format, args...))
		mu.Lock()
		defer mu.Unlock()
		if link != "" && link != last {
			last = link
			fmt.Println("login", link)
		}
	}
}

func handler(host, port, secret string) http.Handler {
	dst := &url.URL{Scheme: "http", Host: "127.0.0.1:" + port}
	proxy := &httputil.ReverseProxy{
		Transport: &http.Transport{ResponseHeaderTimeout: 20 * time.Second},
		ErrorLog:  log.New(io.Discard, "", 0),
		Rewrite: func(r *httputil.ProxyRequest) {
			r.SetURL(dst)
			r.Out.Host = host
			r.Out.Header.Set("X-InkProof-Bridge", secret)
		},
	}
	// Bound the number of local Python workers. A public funnel does not
	// carry a trusted end-user identity, so all clients share these limits.
	slots := make(chan struct{}, 24)
	attempts := rate.NewLimiter(1, 12)
	requests := rate.NewLimiter(20, 60)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		if r.Host != host || r.URL.IsAbs() || r.URL.Host != "" {
			http.Error(w, "Unexpected host", http.StatusForbidden)
			return
		}
		if r.Method != http.MethodGet && r.Method != http.MethodPost {
			http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
			return
		}
		if r.ContentLength < 0 || r.ContentLength > 128*1024 || (r.Method == http.MethodGet && r.ContentLength != 0) {
			http.Error(w, "Invalid request length", http.StatusRequestEntityTooLarge)
			return
		}
		if !requests.Allow() || (r.URL.Path == "/api/pair" && !attempts.Allow()) {
			http.Error(w, "Retry later", http.StatusTooManyRequests)
			return
		}
		select {
		case slots <- struct{}{}:
			defer func() { <-slots }()
			proxy.ServeHTTP(w, r)
		default:
			http.Error(w, "Busy", http.StatusServiceUnavailable)
		}
	})
}

func run() error {
	if len(os.Args) != 3 || !regexp.MustCompile("^inkproof-[a-f0-9]{10}$").MatchString(os.Args[2]) {
		return errors.New("start this helper with inkproof serve --remote")
	}
	// Never enroll via a different project's credentials inherited in the environment.
	for _, entry := range os.Environ() {
		name, _, _ := strings.Cut(entry, "=")
		if strings.HasPrefix(strings.ToUpper(name), "TS_") || strings.HasPrefix(strings.ToUpper(name), "TSNET_") {
			os.Unsetenv(name)
		}
	}
	input := make(chan string, 1)
	go func() {
		reader := bufio.NewScanner(os.Stdin)
		if reader.Scan() {
			input <- reader.Text()
		}
		// Closing the parent pipe must also close the public listener.
		io.Copy(io.Discard, os.Stdin)
		os.Exit(0)
	}()
	node := &tsnet.Server{Dir: os.Args[1], Hostname: os.Args[2], UserLogf: prompts()}
	defer node.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Minute)
	defer cancel()
	st, err := node.Up(ctx)
	if err != nil {
		return errors.New("approval")
	}
	client, err := node.LocalClient()
	if err != nil {
		return errors.New("tailscale connection failed")
	}
	if ipn.CheckFunnelAccess(443, st.Self) != nil || len(st.CertDomains) == 0 {
		link := "https://tailscale.com/s/no-funnel"
		if info, e := client.QueryFeature(ctx, "funnel"); e == nil && loginURL.MatchString(info.URL) {
			link = info.URL
		}
		fmt.Println("enable", link)
		for {
			select {
			case <-ctx.Done():
				return errors.New("approval")
			case <-time.After(5 * time.Second):
			}
			st, err = node.Up(ctx)
			if err == nil && ipn.CheckFunnelAccess(443, st.Self) == nil && len(st.CertDomains) > 0 {
				break
			}
		}
	}
	host := st.CertDomains[0]
	// The first issuance may outlast a browser's TLS handshake timeout.
	// Let tsnet cache it locally before presenting the pairing QR.
	fmt.Println("issuing")
	certCtx, stop := context.WithTimeout(ctx, 2*time.Minute)
	_, _, err = client.CertPair(certCtx, host)
	stop()
	if err != nil {
		return errors.New("certificate")
	}
	cancel()
	fmt.Println("origin", "https://"+host)
	fields := strings.Fields(<-input)
	if len(fields) != 2 || !regexp.MustCompile("^[a-f0-9]{64}$").MatchString(fields[1]) {
		return errors.New("invalid local endpoint")
	}
	port, err := strconv.ParseUint(fields[0], 10, 16)
	if err != nil || port == 0 {
		return errors.New("invalid local port")
	}
	ln, err := node.ListenFunnel("tcp", ":443", tsnet.FunnelOnly())
	if err != nil {
		return errors.New("funnel unavailable")
	}
	defer ln.Close()
	web := &http.Server{
		Handler:           handler(host, fields[0], fields[1]),
		ReadHeaderTimeout: 18 * time.Second, ReadTimeout: 25 * time.Second, WriteTimeout: 35 * time.Second,
		IdleTimeout: 60 * time.Second, MaxHeaderBytes: 16 << 10,
		ErrorLog: log.New(io.Discard, "", 0),
	}
	fmt.Println("ready")
	return web.Serve(ln)
}

func main() {
	// Keep library diagnostics, including proxy connection details, out of the console.
	log.SetOutput(io.Discard)
	if err := run(); err != nil {
		fmt.Println("error", err)
		os.Exit(1)
	}
}
