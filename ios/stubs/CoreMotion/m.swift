import Foundation
public class CMAltitudeData: NSObject { public var pressure: NSNumber { 0 } }
public class CMAltimeter: NSObject { public class func isRelativeAltitudeAvailable() -> Bool { false }; public func startRelativeAltitudeUpdates(to: OperationQueue, withHandler: @escaping (CMAltitudeData?, Error?) -> Void) {}; public func stopRelativeAltitudeUpdates() {} }
public struct CMAcceleration { public var x = 0.0, y = 0.0, z = 0.0 }
public struct CMRotationRate { public var x = 0.0, y = 0.0, z = 0.0 }
public class CMDeviceMotion: NSObject { public var gravity: CMAcceleration { .init() }; public var userAcceleration: CMAcceleration { .init() }; public var rotationRate: CMRotationRate { .init() }; public var timestamp: TimeInterval { 0 } }
public class CMMotionManager: NSObject { public var isDeviceMotionAvailable: Bool { false }; public var deviceMotionUpdateInterval: TimeInterval = 0; public func startDeviceMotionUpdates(to: OperationQueue, withHandler: @escaping (CMDeviceMotion?, Error?) -> Void) {}; public func stopDeviceMotionUpdates() {} }
