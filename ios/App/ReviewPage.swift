// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import Combine
import Foundation
import EdgeholdCore
import UIKit
import WebKit

/// The review page and the Python analysis, served from the app itself under edgehold://app/. Nothing here can stop a recording.
@MainActor
final class ReviewPageModel: NSObject, ObservableObject, WKURLSchemeHandler, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    @Published private(set) var log = ""
    var recorder: (@escaping @Sendable (Recorder) -> Void) -> Void = { _ in }  // does the work on the recorder's queue
    private var stopped: Set<ObjectIdentifier> = [], crashes: [Date] = [], downloads: [ObjectIdentifier: URL] = [:]
    private let files = Bundle.main.resourceURL!.appendingPathComponent("Web", isDirectory: true)  // made by ios/prepare.sh
    private let library = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("library.json")
    private static let home = URL(string: "edgehold://app/web/index.html")!, test = URL(string: "edgehold://app/webengine/test.html")!
    private static let policy = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:"
    private static let types = ["html": "text/html; charset=utf-8", "js": "text/javascript", "mjs": "text/javascript", "css": "text/css", "json": "application/json", "wasm": "application/wasm", "png": "image/png"]

    /// The system's own words for something that went wrong. The screen shows plain words; this is for Sensors, Test.
    func note(_ text: String) { log = text }

    private var opened = false
    lazy var view: WKWebView = {
        let c = WKWebViewConfiguration()
        c.setURLSchemeHandler(self, forURLScheme: "edgehold")
        c.userContentController.add(self, name: "edgehold")
        c.websiteDataStore = .nonPersistent()  // nothing is kept outside our own files
        let v = WKWebView(frame: .zero, configuration: c)
        v.navigationDelegate = self
        v.uiDelegate = self
        if #available(iOS 16.4, *) { v.isInspectable = true }  // Safari on the Mac can look inside: Develop menu
        v.load(URLRequest(url: Self.home))
        opened = true
        return v
    }()

    func load() { view.load(URLRequest(url: Self.home)) }
    func showTest() { view.load(URLRequest(url: Self.test)) }
    func newRecordings() { if opened { view.evaluateJavaScript("window.edgeholdPhone && (window.edgeholdPhone.check(), 0)") } }

    // MARK: files for the page

    func webView(_ w: WKWebView, start task: WKURLSchemeTask) {
        let id = ObjectIdentifier(task), url = task.request.url!, path = url.path
        stopped.remove(id)
        // A real HTTP answer with Content-Type: with a bare URLResponse, WebAssembly refuses to start and Python never loads (seen in WebKitGTK).
        func answer(_ body: Data?, _ ext: String) {
            guard !stopped.contains(id) else { return }  // answering a cancelled request raises an exception
            let h = ["Content-Type": Self.types[ext] ?? "application/octet-stream", "Content-Length": String(body?.count ?? 0), "Cache-Control": "no-store", "Content-Security-Policy": Self.policy]
            task.didReceive(HTTPURLResponse(url: url, statusCode: body == nil ? 404 : 200, httpVersion: "HTTP/1.1", headerFields: h)!)
            task.didReceive(body ?? Data())
            task.didFinish()
        }
        func fromRecorder(_ ext: String, _ work: @escaping @Sendable (Recorder) -> Data?) {
            recorder { r in let d = work(r); DispatchQueue.main.async { answer(d, ext) } }
        }
        if path == "/library.json" { return answer((try? Data(contentsOf: library)) ?? Data("[]".utf8), "json") }
        if path == "/recordings.json" {
            return fromRecorder("json") { r in
                try? JSONSerialization.data(withJSONObject: r.finished().map { ["name": $0.part.name, "size": $0.part.size, "incomplete": $0.incomplete] as [String: Any] })
            }
        }
        if path.hasPrefix("/recordings/") {
            let name = String(path.dropFirst(12))
            return fromRecorder("skr") { r in r.finished().first { $0.part.name == name }.flatMap { try? Data(contentsOf: $0.part.url) } }
        }
        let f = files.appendingPathComponent(path).standardizedFileURL
        guard f.path.hasPrefix(files.standardizedFileURL.path + "/"), var d = try? Data(contentsOf: f) else { return answer(nil, "txt") }
        if path == "/web/index.html", let end = d.range(of: Data("</body>".utf8)) { d.insert(contentsOf: Data("<script type=\"module\" src=\"../webengine/phone.js\"></script>".utf8), at: end.lowerBound) }
        answer(d, f.pathExtension)
    }

    func webView(_ w: WKWebView, stop task: WKURLSchemeTask) { stopped.insert(ObjectIdentifier(task)) }

    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let b = m.body as? [String: Any], let op = b["op"] as? String else { return }
        switch op {
        case "save":
            guard let s = b["files"] as? String else { return }
            do {
                try FileManager.default.createDirectory(at: library.deletingLastPathComponent(), withIntermediateDirectories: true)
                try Data(s.utf8).write(to: library, options: .atomic)
            } catch { log = "Reports not saved: \(error.localizedDescription)" }
        case "delete": let names = b["names"] as? [String] ?? []; recorder { $0.delete(names) }
        case "analysed": if b["ok"] as? Bool == false { log = "\(b["name"] ?? ""): \(b["detail"] ?? "")" }
        default: log = b["text"] as? String ?? ""
        }
    }

    // MARK: the page crashed

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) {
        // iOS removed the page's process, usually for memory. The recorder does not notice. Load again, but not for ever: the same file may do it every time.
        crashes = crashes.filter { $0.timeIntervalSinceNow > -300 } + [Date()]
        log = "The page was restarted (\(crashes.count))"
        if crashes.count <= 3 { load() } else { log += ". Stopped trying. Your recordings are safe." }
    }

    // MARK: links and exports

    // The async forms on purpose: the closure types of the others differ between SDK versions, and a mismatch is ignored without an error.
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction) async -> WKNavigationActionPolicy {
        if a.shouldPerformDownload { return .download }
        return ["edgehold", "blob", "about"].contains(a.request.url?.scheme ?? "") ? .allow : .cancel
    }
    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }

    func download(_ d: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename name: String) async -> URL? {
        let u = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try? FileManager.default.createDirectory(at: u, withIntermediateDirectories: true)
        downloads[ObjectIdentifier(d)] = u.appendingPathComponent(name)
        return downloads[ObjectIdentifier(d)]
    }

    func downloadDidFinish(_ d: WKDownload) {
        guard let u = downloads.removeValue(forKey: ObjectIdentifier(d)), let top = view.window?.rootViewController else { return }
        let s = UIActivityViewController(activityItems: [u], applicationActivities: nil)
        s.popoverPresentationController?.sourceView = view
        (top.presentedViewController ?? top).present(s, animated: true)
    }
}
