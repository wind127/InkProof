package main

import (
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// These values appear only in synthetic requests. Never call run(), start a
// Tailscale node or resolve the public hostname in a test.
const (
	publicHost   = "inkproof.sample-tail.ts.net"
	bridgeHeader = "X-InkProof-Bridge"
)

// Use a synthetic 32-byte pattern in the same hex format as the bridge input.
var testSecret = strings.Repeat("a5", 32)

func localProxy(t *testing.T, backend http.HandlerFunc) http.Handler {
	t.Helper()
	s := httptest.NewServer(backend)
	t.Cleanup(s.Close)
	host, port, err := net.SplitHostPort(s.Listener.Addr().String())
	if err != nil || host != "127.0.0.1" {
		t.Fatal("expected an IPv4 loopback test backend")
	}
	return handler(publicHost, port, testSecret)
}

func browserRequest(method, path, body string) *http.Request {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.Host = publicHost
	if method == http.MethodPost {
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("Origin", "https://"+publicHost)
	}
	return r
}

func TestHandlerForwardsOnlyWithManagedBridgeHeader(t *testing.T) {
	const cookie = "__Host-inkproof-demo=example"
	const setCookie = cookie + "; Path=/; Secure; HttpOnly; SameSite=Lax"
	const body = "{\"text\":\"请核对公式\"}"
	h := localProxy(t, func(w http.ResponseWriter, r *http.Request) {
		ip, _, err := net.SplitHostPort(r.RemoteAddr)
		if err != nil || ip != "127.0.0.1" || r.Host != publicHost {
			t.Errorf("unexpected local hop: %s, host %q", r.RemoteAddr, r.Host)
		}
		if values := r.Header.Values(bridgeHeader); len(values) != 1 || values[0] != testSecret {
			t.Error("backend must receive exactly one server-controlled bridge marker")
		}
		for _, header := range []string{"X-Forwarded-Host", "X-Forwarded-For", "X-Forwarded-Proto", "Forwarded"} {
			if r.Header.Get(header) != "" {
				t.Errorf("untrusted forwarding header reached backend: %s", header)
			}
		}
		if strings.Contains(r.Header.Get("Authorization"), testSecret) {
			t.Error("bridge credential must remain separate from browser Authorization")
		}
		switch r.Method {
		case http.MethodGet:
			if r.RequestURI != "/api/state?since=7" || r.Header.Get("Cookie") != cookie {
				t.Error("lost path, query or pairing cookie on state poll")
			}
		case http.MethodPost:
			raw, err := io.ReadAll(r.Body)
			if err != nil || string(raw) != body || r.RequestURI != "/api/action" ||
				r.Header.Get("Content-Type") != "application/json" || r.Header.Get("Origin") != "https://"+publicHost {
				t.Error("lost action body, content type, path or origin")
			}
		default:
			t.Errorf("unexpected outgoing method %s", r.Method)
		}
		w.Header().Set("Set-Cookie", setCookie)
		w.WriteHeader(http.StatusAccepted)
		io.WriteString(w, "synthetic response")
	})

	for _, r := range []*http.Request{
		browserRequest(http.MethodGet, "/api/state?since=7", ""),
		browserRequest(http.MethodPost, "/api/action", body),
	} {
		r.Header.Set("Authorization", "Bearer browser-supplied")
		r.Header.Set("Cookie", cookie)
		r.Header.Add(bridgeHeader, "untrusted-1")
		r.Header.Add(bridgeHeader, "untrusted-2")
		r.Header.Set("X-Forwarded-Host", "other.invalid")
		r.Header.Set("X-Forwarded-For", "192.0.2.7")
		r.Header.Set("X-Forwarded-Proto", "http")
		r.Header.Set("Forwarded", "host=other.invalid")
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != http.StatusAccepted || w.Body.String() != "synthetic response" ||
			w.Header().Get("Set-Cookie") != setCookie || w.Header().Get("Cache-Control") != "no-store" {
			t.Errorf("lost response status, body or headers on %s", r.Method)
		}
		if w.Header().Get(bridgeHeader) != "" || strings.Contains(w.Body.String(), testSecret) {
			t.Error("bridge secret exposed to the browser")
		}
	}
}

func TestHandlerRejectsUnsafeRequestsBeforeProxying(t *testing.T) {
	var calls atomic.Int32
	h := localProxy(t, func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		w.WriteHeader(http.StatusNoContent)
	})
	check := func(t *testing.T, r *http.Request, want int) {
		t.Helper()
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		if w.Code != want || w.Header().Get("Cache-Control") != "no-store" {
			t.Errorf("got %d, expected %d with no-store", w.Code, want)
		}
	}
	for _, host := range []string{"", "127.0.0.1", publicHost + ".invalid", "other.sample-tail.ts.net", publicHost + ":8080"} {
		t.Run("host="+host, func(t *testing.T) {
			r := browserRequest(http.MethodGet, "/api/state", "")
			r.Host = host
			r.Header.Set("X-Forwarded-Host", publicHost)
			r.Header.Set("Forwarded", "host="+publicHost)
			r.Header.Set("Authorization", "Bearer browser-supplied")
			r.Header.Set(bridgeHeader, "browser-supplied")
			check(t, r, http.StatusForbidden)
		})
	}
	absolute := browserRequest(http.MethodGet, "https://"+publicHost+"/api/state", "")
	check(t, absolute, http.StatusForbidden)
	authority := browserRequest(http.MethodGet, "/api/state", "")
	authority.URL.Host = publicHost
	check(t, authority, http.StatusForbidden)

	for _, method := range []string{"HEAD", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"} {
		t.Run(method, func(t *testing.T) {
			r := browserRequest(http.MethodGet, "/api/action", "")
			r.Method = method
			check(t, r, http.StatusMethodNotAllowed)
		})
	}
	check(t, browserRequest(http.MethodGet, "/api/state", "unexpected"), http.StatusRequestEntityTooLarge)
	check(t, browserRequest(http.MethodPost, "/api/action", strings.Repeat("x", 128*1024+1)), http.StatusRequestEntityTooLarge)
	chunked := browserRequest(http.MethodPost, "/api/action", "{}")
	chunked.ContentLength = -1
	chunked.TransferEncoding = []string{"chunked"}
	check(t, chunked, http.StatusRequestEntityTooLarge)
	if calls.Load() != 0 {
		t.Fatalf("%d rejected requests reached the backend", calls.Load())
	}
}

func TestHandlerAllowsExactBodyLimit(t *testing.T) {
	const limit = 128 * 1024
	h := localProxy(t, func(w http.ResponseWriter, r *http.Request) {
		n, err := io.Copy(io.Discard, r.Body)
		if err != nil || n != limit || r.ContentLength != limit {
			t.Errorf("bad forwarded body length: %d", n)
		}
		w.WriteHeader(http.StatusNoContent)
	})
	w := httptest.NewRecorder()
	h.ServeHTTP(w, browserRequest(http.MethodPost, "/api/action", strings.Repeat("x", limit)))
	if w.Code != http.StatusNoContent {
		t.Errorf("boundary request rejected with %d", w.Code)
	}
}

func TestHandlerPairingBurstDoesNotBlockNormalPolling(t *testing.T) {
	h := localProxy(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	})
	// Do not depend on the exact timing of a token refresh.
	for i := 0; i < 32; i++ {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, browserRequest(http.MethodPost, "/api/pair", "{}"))
		if w.Code == http.StatusTooManyRequests {
			poll := httptest.NewRecorder()
			h.ServeHTTP(poll, browserRequest(http.MethodGet, "/api/state", ""))
			if i == 0 || poll.Code != http.StatusNoContent {
				t.Error("pairing limit must allow an initial request and independent state polling")
			}
			return
		}
		if w.Code != http.StatusNoContent {
			t.Fatalf("unexpected pair status %d", w.Code)
		}
	}
	t.Fatal("a burst of pairing attempts should be rate limited")
}

func TestHandlerBoundsConcurrentWorkers(t *testing.T) {
	const workers = 24
	started := make(chan struct{}, workers+1)
	release := make(chan struct{})
	h := localProxy(t, func(w http.ResponseWriter, r *http.Request) {
		started <- struct{}{}
		<-release
		w.WriteHeader(http.StatusNoContent)
	})
	done := make(chan int, workers+1)
	request := func() {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, browserRequest(http.MethodGet, "/api/state", ""))
		done <- w.Code
	}
	deadline := time.After(10 * time.Second)
	defer func() {
		close(release)
		for i := 0; i < workers; i++ {
			select {
			case code := <-done:
				if code != http.StatusNoContent {
					t.Errorf("in-flight request got %d", code)
				}
			case <-time.After(5 * time.Second):
				t.Error("blocked workers did not exit")
				return
			}
		}
	}()
	for i := 0; i < workers; i++ {
		go request()
	}
	for i := 0; i < workers; i++ {
		select {
		case <-started:
		case <-deadline:
			t.Fatal("local test workers did not start")
		}
	}
	go request()
	select {
	case status := <-done:
		if status != http.StatusServiceUnavailable {
			t.Fatalf("overflow request got %d, want 503", status)
		}
	case <-started:
		t.Fatal("overflow request reached the backend")
	case <-deadline:
		t.Fatal("overflow request must fail promptly")
	}
}
