import Foundation
public typealias CLLocationAccuracy = Double
public let kCLLocationAccuracyBest = 0.0, kCLDistanceFilterNone = 0.0
public enum CLAuthorizationStatus { case notDetermined, restricted, denied, authorizedAlways, authorizedWhenInUse }
public enum CLActivityType { case other, otherNavigation }
public struct CLLocationCoordinate2D { public var latitude = 0.0, longitude = 0.0 }
public class CLLocation: NSObject { public var coordinate: CLLocationCoordinate2D { .init() }; public var altitude: Double { 0 }; public var horizontalAccuracy: Double { 0 }; public var verticalAccuracy: Double { 0 }
    public var speed: Double { 0 }; public var speedAccuracy: Double { 0 }; public var course: Double { 0 }; public var timestamp: Date { Date() } }
public class CLLocationManager: NSObject { public override init() {}
    public weak var delegate: CLLocationManagerDelegate?; public var desiredAccuracy = 0.0, distanceFilter = 0.0, activityType = CLActivityType.other, pausesLocationUpdatesAutomatically = true, allowsBackgroundLocationUpdates = false, showsBackgroundLocationIndicator = false
    public var authorizationStatus: CLAuthorizationStatus { .denied }; public func requestWhenInUseAuthorization() {}; public func startUpdatingLocation() {}; public func stopUpdatingLocation() {} }
public protocol CLLocationManagerDelegate: NSObjectProtocol { func locationManagerDidChangeAuthorization(_ manager: CLLocationManager); func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]); func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) }
public class CLBackgroundActivitySession: NSObject { public override init() {}; public func invalidate() {} }
