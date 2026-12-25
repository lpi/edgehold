import Foundation
import UIKit
@_exported import FoundationNetworking
@MainActor public protocol WKURLSchemeTask: NSObjectProtocol { var request: URLRequest { get }; func didReceive(_ r: URLResponse); func didReceive(_ d: Data); func didFinish() }
@MainActor public protocol WKURLSchemeHandler: NSObjectProtocol { func webView(_ webView: WKWebView, start urlSchemeTask: WKURLSchemeTask); func webView(_ webView: WKWebView, stop urlSchemeTask: WKURLSchemeTask) }
@MainActor public class WKScriptMessage: NSObject { public var body: Any { 0 } }
@MainActor public protocol WKScriptMessageHandler: NSObjectProtocol { func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) }
@MainActor public class WKUserContentController: NSObject { public func add(_ h: WKScriptMessageHandler, name: String) {} }
@MainActor public class WKWebsiteDataStore: NSObject { public class func nonPersistent() -> WKWebsiteDataStore { fatalError() } }
@MainActor public class WKWebViewConfiguration: NSObject { public override init() {}; public var userContentController: WKUserContentController { fatalError() }; public var websiteDataStore: WKWebsiteDataStore { get { fatalError() } set {} }; public func setURLSchemeHandler(_ h: WKURLSchemeHandler?, forURLScheme: String) {} }
public enum WKNavigationActionPolicy { case cancel, allow, download }
@MainActor public class WKNavigation: NSObject {}
@MainActor public class WKNavigationAction: NSObject { public var request: URLRequest { fatalError() }; public var shouldPerformDownload: Bool { false } }
@MainActor public protocol WKDownloadDelegate: NSObjectProtocol { func download(_ d: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String) async -> URL?; func downloadDidFinish(_ d: WKDownload) }
@MainActor public class WKDownload: NSObject { public weak var delegate: WKDownloadDelegate? }
@MainActor public protocol WKUIDelegate: NSObjectProtocol {}
@MainActor public protocol WKNavigationDelegate: NSObjectProtocol { func webViewWebContentProcessDidTerminate(_ webView: WKWebView)
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction) async -> WKNavigationActionPolicy; func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) }
@MainActor public class WKWebView: UIView { public init(frame: CGRect, configuration: WKWebViewConfiguration) {}; public weak var navigationDelegate: WKNavigationDelegate?; public weak var uiDelegate: WKUIDelegate?; public var isInspectable = false
    @discardableResult public func load(_ r: URLRequest) -> WKNavigation? { nil }; public func evaluateJavaScript(_ s: String, completionHandler: (@MainActor (Any?, Error?) -> Void)? = nil) {} }
