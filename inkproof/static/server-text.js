'use strict';

// Only for server errors and system-generated labels. Leave the original
// message intact when talking to a server with unfamiliar wording.
const serverMessagesEn = {
  // Session, pairing and workspace
  '请使用已配置的远程入口': 'Use the configured remote address.',
  '请使用配对时的地址': 'Use the address you paired with.',
  '没有该页面': 'Page not found.',
  '请求过长或没有内容': 'The request is empty or too large.',
  '请从本机配对页面提交': 'Use the pairing page served by this computer.',
  '请提交 JSON': 'Send the request as JSON.',
  '配对信息格式错误': 'Invalid pairing information.',
  '配对码已用过、已过期或无效，请重新扫码。': 'The pairing code is used, expired or invalid. Scan a new code.',
  '此浏览器尚未配对或授权已失效，请重新扫码。': 'This browser needs pairing. Scan a new code.',
  '请使用本次启动时显示的完整链接或访问码': 'Use the full link or access code shown when the server started.',
  '没有该操作': 'Unknown operation.',
  '无法解析 JSON': 'Invalid JSON.',
  'JSON 对象包含重复字段': 'Duplicate field in JSON object.',
  '无法读取或保存工作区，请检查本机文件与权限': 'Cannot read or save the workspace. Check files and permissions on the computer.',
  '单份原稿上限为 40 MiB': 'The manuscript must be 40 MiB or smaller.',
  '没有找到工作区，请先运行 inkproof relay、init 或 demo': 'Workspace not found. Run inkproof relay, init or demo first.',
  '工作区尚未初始化': 'Initialize the workspace first.',
  '工作区与指定的评审轮次不匹配，已取消操作': 'Action canceled. The workspace belongs to a different review round.',
  '找不到原稿，请恢复原路径或新建工作区': 'Manuscript missing. Restore it to its original path or start a new workspace.',
  '原稿已变动，已暂停操作。请恢复原稿或为新版本另开工作区。': 'Paused because the manuscript changed. Restore the original or open a new workspace for this version.',
  '工作区已有更新，请刷新后再导出': 'The workspace changed. Refresh before exporting.',
  '请指定要导出的版本': 'Choose a version to export.',
  '记录查询参数重复或无效': 'Duplicate or invalid history parameters.',
  '请指定要查看的版本': 'Choose a version to view.',
  '记录偏移量应为非负整数': 'The history offset must be a nonnegative integer.',
  '记录编号无效': 'Invalid history ID.',

  // Replies
  '中转模式仅支持查看记录和提交反馈': 'Relay mode only supports viewing messages and sending feedback.',
  '消息字段不完整或包含未授权字段': 'Missing or unexpected message fields.',
  '请使用消息中转工作区': 'Use a relay workspace.',
  '消息格式无效': 'Invalid message format.',
  '该请求编号已用于不同内容，请刷新后重新提交': 'This request ID was used for different content. Refresh and try again.',
  '本轮消息内容超过上限，请新建工作区': 'The message size limit for this round was reached. Start a new workspace.',
  '本轮消息过多，请新建工作区': 'Too many messages in this round. Start a new workspace.',
  '评审输出语言仅支持简体中文或英文': 'Choose English or Simplified Chinese for review output.',
  '手机只能提交作者回复': 'Only author replies can be sent from the phone.',
  '请提供本轮编号': 'Provide the current round ID.',
  '工作区轮次已改变，请重新打开页面': 'The review round changed. Reopen the page.',
  '找不到该条目': 'Item not found.',
  '作者回复类型无效': 'Invalid reply type.',
  'after 应为该条目的最新消息序号': 'The reply must reference the latest message in this thread.',
  '该条目已有新消息，请刷新并核对后再回复': 'New messages arrived. Refresh and read them before replying.',
  '收到修改结果后才能接受或退回': 'Wait for a result before accepting or returning it.',

  // Optional desktop controls
  '桌面设置不接受查询参数': 'Desktop settings do not accept query parameters.',
  '中转通道已更换，请在电脑上重新绑定原会话': 'The relay changed. Reconnect the original conversation on your computer.',
  '未识别到绑定的原会话。请在电脑上显示带本次绑定标记的聊天，再重新读取。': 'Open the conversation with the current binding code on your computer, then read settings again.',
  '桌面控件不可用。请在电脑上检查权限弹窗或菜单，确认实际设置后再读取。': 'Desktop controls unavailable. Check permission prompts, menus and settings on your computer, then try again.',
  '桌面选择已变化或读取结果已过期，请重新读取后再选择。': 'The desktop settings changed or expired. Read them again before choosing.',
  '请在电脑上只保留一个可见的 Codex 主窗口，并显示绑定的原会话。': 'Keep one Codex window visible with the linked conversation open.',
  '目标控件在窗口外，请在电脑上调整窗口大小并重新读取。': 'The control is outside the window. Resize the window, then read settings again.',
  '桌面响应较慢，已停止操作。请核对电脑上的选择并重新读取。': 'Stopped waiting for the desktop. Check your selection on the computer, then read settings again.',
  '电脑上已有模型菜单打开，请先关闭菜单再读取。': 'Close the model menu on your computer before reading settings.',
  '请先在电脑上确认 Persistent 模式。手机不会调整该开关。': 'Check Persistent mode on your computer. The phone cannot change it.',
  '桌面菜单仍打开，请在电脑上核对设置后关闭菜单。': 'Check the settings on your computer and close the open menu.',
  '桌面正在处理另一次操作，请稍后重新读取。': 'The desktop is busy. Read settings again in a moment.',
  '请选择列表中的其他模型': 'Choose a different model from the list.',
  '请选择范围内的其他推理强度': 'Choose another available reasoning level.',
  '桌面操作或字段无效': 'Invalid desktop action or field.',
  '桌面未确认新模型，请检查可用模型和权限后重新读取。': 'The desktop did not confirm the new model. Check available models and permissions, then read settings again.',
  '桌面强度与请求不符，请核对后重新读取。': 'The reasoning level differs from your request. Check the desktop and read settings again.',
  '无法启动桌面控制，请检查电脑端的 cua-driver.exe 安装和权限': 'Cannot start desktop controls. Check the cua-driver.exe installation and permissions.',
  '无法确认 Codex 桌面端状态，请在电脑上核对后刷新': 'Cannot confirm the Codex desktop state. Check your computer, then refresh.',
  '桌面端响应超时，请核对当前设置后刷新': 'The desktop timed out. Check the current settings, then refresh.',

  // Codex tasks
  '此工作区未开启 Codex 直连': 'Direct Codex access is disabled for this workspace.',
  '本轮已有意见，请选择需要试改的条目': 'This round already has reviews. Select items to revise.',
  '请先完成评审并选择需要试改的条目': 'Complete the review and select items to revise first.',
  '请先同意试改、附条件试改或退回重改': 'Approve a revision, add conditions or return a draft first.',
  '单个段落或任务过长，请缩小范围后再试': 'A paragraph or task is too long. Narrow the scope and try again.',
  '本次内容过多，请按章评审或减少同时试改的条目': 'Too much content. Review one chapter or revise fewer items at a time.',
  'Codex 回复字段不完整或包含多余字段，请重试': 'The Codex response has missing or extra fields. Try again.',
  'Codex 返回的条目数量或格式不正确': 'Codex returned an invalid item count or format.',
  'Codex 返回了不符合要求的字段类型或选项': 'Codex returned an invalid field type or option.',
  '单批评审超出 15 条意见，请重试': 'A batch exceeded 15 review items. Try again.',
  'Codex 返回了重复或未授权的编号，未导入本次试改': 'No revisions imported. Codex returned duplicate or unauthorized IDs.',
  'Codex 没有说明跳过原因，请重试': 'Codex skipped an item without a reason. Try again.',
  'Codex 遗漏了部分条目，未导入本次试改，请重试': 'Codex missed some items. No revisions imported. Try again.',
  'Codex 正在处理本轮内容，请完成后再操作': 'Wait for the current Codex task to finish.',
  '请在电脑上启用直连': 'Enable direct Codex access on your computer.',
  '请指定有效的本轮版本和评审或试改操作': 'Choose a valid version and a review or revision task.',
  '演示不能调用 Codex': 'The demo cannot run Codex.',
  '无法启动任务': 'Could not start the task.',
  '试改失败，请重试': 'Revision failed. Try again.',
  '任务未完成，请检查电脑上的 Codex 和工作区后重试': 'The task failed. Check Codex and the workspace on your computer, then try again.',
  '本轮内容已变化，已丢弃过期结果。请刷新后重新确认。': 'This round changed. Outdated results were discarded. Refresh and confirm again.',
  '评审': 'Review',
  '引文无法唯一匹配，已略过': 'Skipped because the quote did not match exactly one passage.',
  '未找到可用的 Codex CLI，请在电脑上安装并确认 codex 在 PATH 中': 'Install Codex CLI on your computer and make sure codex is on PATH.',
  'Codex 返回格式不正确，请重试或减少本次试改条数': 'Invalid Codex response format. Try again or revise fewer items.',
  'Codex 尚未登录或登录已失效，请在电脑上执行 codex login 后重试': 'Run codex login on your computer to sign in, then try again.',
  '当前 Codex CLI 不支持所需的隔离参数，请更新后重试': 'Update Codex CLI to support the required isolation options.',
  'Codex 已达到使用上限，请稍后重试': 'Codex usage limit reached. Try again later.',
  'Codex 执行失败，请在电脑上检查登录、网络和 CLI 版本': 'Codex failed. Check your sign-in, network and CLI version on the computer.',
  'Codex 运行超时，请减少本次试改条数后重试': 'Codex timed out. Try revising fewer items.',
  'Codex 返回内容过长，请减少本次试改条数': 'The Codex response is too long. Revise fewer items.',
  'Codex 任务参数无效': 'Invalid Codex task parameters.',
  'Codex 输入或输出约束格式无效': 'Invalid Codex input or output schema.',
  '无法启动 Codex 或读写临时目录，请在电脑上检查安装和权限': 'Cannot run Codex or access temporary files. Check installation and permissions on the computer.',

  // Decisions, history and excluded changes
  '待决定': 'Awaiting decision',
  '同意试改': 'Approved for revision',
  '附条件试改': 'Approved with conditions',
  '保留原文': 'Kept original',
  '稍后看': 'Deferred',
  '待核对': 'Awaiting review',
  '已接受': 'Accepted',
  '退回重改': 'Returned for revision',
  '提交试改': 'Draft submitted',
  '排除计划外改动': 'Unplanned change dismissed',
  '没有对应的评审意见': 'No matching review item.',
  '同一批次重复提交': 'Duplicate submission in this batch.',
  '作者未授权，或已有待验收、已处理的试改': 'The author did not approve a revision, or a draft is pending or resolved.',
  '改动位置或原文超出了作者确认的范围': 'The location or original text falls outside the approved scope.',
  '提交的文字没有变化': 'The text is unchanged.',
  '无法安全替换': 'Cannot safely replace this text.',
  '请求应为 JSON 对象': 'The request must be a JSON object.',
  '工作区已有更新，请刷新或重新读取 context 后再试。': 'The workspace changed. Refresh or run context again before retrying.',
  '原稿已变化，请使用新的工作区重新评审。': 'The manuscript changed. Review it in a new workspace.',
  '本轮意见过多，请按章分开评审': 'Too many items in this round. Review one chapter at a time.',
  '没有可评审的正文': 'No text is available for review.',
  '隔离区已满，请新开一轮': 'The limit for excluded changes was reached. Start a new round.',
  '未知操作': 'Unknown action.',
  '请选择有效的决定，附条件时须填写要求': 'Choose a valid decision and enter any required conditions.',
  '必须先有试改才能核对': 'A draft is required before you can check it.',
  '尚未接受任何试改': 'No revisions have been accepted.',

  // Document validation
  '仅支持 Markdown、LaTeX 和 DOCX 文档': 'Use a Markdown, LaTeX or DOCX document.',
  'DOCX 压缩包或正文 XML 损坏，无法安全读取': 'The DOCX archive or document XML is corrupt.',
  '每条修改都应包含原文位置和替换文本': 'Each change needs a location and replacement text.',
  '找不到指定的原文行或段落': 'The selected line or paragraph could not be found.',
  '请先将源文件另存为 UTF-8 编码': 'Save the source file as UTF-8 first.',
  '源文件含空字节，请检查格式和编码': 'The source contains null bytes. Check its format and encoding.',
  '源文件超过 20 万行，请分章处理': 'The source exceeds 200,000 lines. Split it into chapters.',
  'DOCX 压缩包包含重复或异常路径': 'The DOCX archive contains duplicate or invalid paths.',
  '请另存为无签名、无宏的 DOCX 副本': 'Save a DOCX copy without signatures or macros.',
  '不支持加密或特殊压缩方式的 DOCX': 'Unsupported DOCX encryption or compression.',
  'DOCX 解压体积或压缩比过大，请拆分文档': 'Split the DOCX file to reduce its extracted size or compression ratio.',
  'DOCX 缺少 word/document.xml 正文': 'The DOCX file is missing word/document.xml.',
  'DOCX 正文 XML 过大，请拆分文档': 'The DOCX document XML is too large. Split the document.',
  'DOCX 正文包含不支持的 XML 声明、编码或过多节点': 'The DOCX file has an unsupported XML declaration, encoding or node count.',
  '仅支持不含 DTD 的 UTF-8 Word 正文': 'Use a UTF-8 Word document without a DTD.',
  '无法识别 DOCX 正文结构，请另存为常规 Word 文档': 'Unrecognized DOCX structure. Save as a standard Word document.',
  'Word 文字节点结构异常': 'Invalid Word text structure.',
  '无法核对 Word 文字节点，请重新保存文档': 'Cannot verify the Word text. Save the document again.',
  'Word 文字节点包含复杂 XML，请缩小修改范围': 'This Word text contains complex XML. Select a smaller passage.',
  '该 Word 文字节点有特殊空格设置，请避开首尾空白': 'Word uses special spacing here. Leave leading and trailing spaces unchanged.',
  'DOCX 压缩包过大或部件过多，请拆分文档': 'The DOCX file is too large or contains too many parts. Split it into smaller files.',
};

const locatedErrorsEn = {
  '对应段落不存在': 'Paragraph not found.',
  '原文重复，请给出段内 start 字符位置（从 0 开始）': 'The text appears more than once. Specify its zero-based start offset.',
  '引文与原稿不一致，请按 context 原样摘录': 'The quote differs from the manuscript. Copy it exactly from context.',
  '严重程度无效': 'Invalid severity.',
  '缺少 after，不会默认删除原文': 'Missing replacement text. The original will be kept.',
  '修改范围无效，须选中同一段内的非空原文': 'Select text within one paragraph.',
  '选中内容与原文不一致，请重新定位': 'The selection no longer matches the original. Select the passage again.',
  '替换内容须为单行文字，不能含控制字符': 'Use a single line without control characters.',
  '修改范围重叠，请先合并冲突意见': 'The changes overlap. Merge the conflicting suggestions first.',
  '替换内容不能新增换行、制表符或其他控制字符': 'Do not add line breaks, tabs or other control characters.',
  '修改涉及方括号中的文献编号，请保留原有引用和排版': 'Keep bracketed citations and their formatting intact.',
  '修改涉及字段、公式、链接或跨越不同格式，请缩小到同格式的普通文字': 'Select plain text with consistent formatting, outside fields, equations and links.',
};

function serverTextEn(value) {
  if (typeof value !== 'string' || !value) return value;
  if (Object.hasOwn(serverMessagesEn, value)) return serverMessagesEn[value];

  let m = /^Codex 正在(评审|试改)(?:，共 (\d+) 批| · 第 (\d+) \/ (\d+) 批)$/.exec(value);
  if (m) {
    const action = m[1] === '评审' ? 'Codex reviewing' : 'Codex revising';
    const progress = m[2] ? m[2] + (m[2] === '1' ? ' batch' : ' batches') : 'Batch ' + m[3] + ' of ' + m[4];
    return action + ' · ' + progress;
  }

  // Only the first skip of a review can be a system reason. Keep all
  // model-supplied explanations verbatim, including punctuation and newlines.
  m = /^(?:评审完成，新增 (\d+) 条意见|本次没有可定位的评审意见|试改完成，新增 (\d+) 条待核对(?:，另有 (\d+) 处已隔离)?)(?:。跳过 (\d+) 条。(评审|[\w-]{1,40}) · ([\s\S]*))?$/.exec(value);
  if (m) {
    const [, reviews, drafts, excluded, skipped, id, reason] = m;
    let message = 'No review items could be matched to the manuscript.';
    if (reviews) message = 'Review complete. Added ' + reviews + (reviews === '1' ? ' item.' : ' items.');
    if (drafts) message = 'Revision complete. ' + drafts + (drafts === '1' ? ' draft' : ' drafts') + ' ready to check.';
    if (excluded) message += ' Excluded ' + excluded + (excluded === '1' ? ' change.' : ' changes.');
    if (!skipped) return message;
    const system = id === '评审' && reason === '引文无法唯一匹配，已略过';
    const detail = system ? 'Review · ' + serverMessagesEn[reason] : id + ' · ' + reason;
    return message + ' Skipped ' + skipped + '. ' + detail;
  }

  m = /^([\w-]{1,40}) (.+)$/.exec(value);
  if (m && Object.hasOwn(locatedErrorsEn, m[2])) return m[1] + ' · ' + locatedErrorsEn[m[2]];
  m = /^第 (\d+) 行修改涉及公式、引用、代码或排版标记，请只选取普通正文$/.exec(value);
  if (m) return 'Line ' + m[1] + ' · Select plain text outside equations, citations, code and markup.';
  m = /^与已接受的 ([\w-]{1,40}) 位置重叠。请先撤销其中一处，或让 AI 合并建议。$/.exec(value);
  if (m) return 'Overlaps accepted item ' + m[1] + '. Undo one change or ask the AI to merge them.';
  m = /^意见编号重复或非法 ([\w-]{1,40})$/.exec(value);
  if (m) return 'Invalid or duplicate review ID ' + m[1] + '.';
  m = /^(id|clientId|requestId) 格式无效$/.exec(value);
  if (m) return 'Invalid ' + m[1] + ' format.';
  m = /^(reviews|changes) 应为包含 1 到 (\d+) 个对象的数组$/.exec(value);
  if (m) return m[1] + ' must contain 1 to ' + m[2] + ' objects.';

  m = /^(作者回复|id|title|before|after|block|section|text|reason|suggestion|comment|decision|verdict|note|feedback) (.+)$/.exec(value);
  if (m) {
    const field = m[1] === '作者回复' ? 'Reply' : m[1];
    if (['含有非法字符', '有非法字符'].includes(m[2])) return field + ' contains invalid characters.';
    const limit = /^(?:须为|需要)(非空、|非空且)?不超过 (\d+) 字的(?:文本|字符串)$/.exec(m[2]);
    if (limit) return field + ' must contain ' + (limit[1] ? '1 to ' : 'at most ') + limit[2] + ' characters.';
  }
  return value;
}
