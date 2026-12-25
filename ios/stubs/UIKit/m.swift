import Foundation
@MainActor open class UIView: NSObject { public var window: UIWindow? { nil } }
@MainActor public class UIWindow: UIView { public var rootViewController: UIViewController? { nil } }
@MainActor public class UIPopoverPresentationController: NSObject { public var sourceView: UIView? }
@MainActor open class UIViewController: NSObject { public var presentedViewController: UIViewController? { nil }; public var popoverPresentationController: UIPopoverPresentationController? { nil }; public func present(_ v: UIViewController, animated: Bool, completion: (() -> Void)? = nil) {} }
@MainActor public class UIActivityViewController: UIViewController { public init(activityItems: [Any], applicationActivities: [Any]?) {} }
