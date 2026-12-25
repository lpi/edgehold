// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import CoreLocation
import CoreMotion
import Foundation
import EdgeholdCore

/// Speed and place, and the reason iOS lets the app go on working with the screen off. Started while the app is on screen; that is a condition.
final class PlaceSource: NSObject, SensorSource, CLLocationManagerDelegate {
    let name = "Speed"
    let owesData = false
    private let queue: DispatchQueue, clock: HostClock
    private weak var sink: SensorSink?
    private var manager: CLLocationManager?, session: Any?
    private let altimeter = CMAltimeter()

    init(queue: DispatchQueue, clock: HostClock) { self.queue = queue; self.clock = clock }

    func start(_ sink: SensorSink) {
        self.sink = sink
        DispatchQueue.main.async { [self] in  // Core Location answers on the thread where the manager was made
            let m = CLLocationManager()
            m.delegate = self
            m.desiredAccuracy = kCLLocationAccuracyBest
            m.distanceFilter = kCLDistanceFilterNone
            m.activityType = .otherNavigation
            m.pausesLocationUpdatesAutomatically = false  // a long lift queue must not end the day
            m.allowsBackgroundLocationUpdates = true      // needs the background mode "location" in Info.plist, otherwise this line crashes
            m.showsBackgroundLocationIndicator = true
            manager = m
            if m.authorizationStatus == .notDetermined { m.requestWhenInUseAuthorization() }
            if #available(iOS 17.0, *) { session = CLBackgroundActivitySession() }
            m.startUpdatingLocation()
        }
        guard CMAltimeter.isRelativeAltitudeAvailable() else { return }
        let q = OperationQueue()
        q.underlyingQueue = queue
        altimeter.startRelativeAltitudeUpdates(to: q) { [weak self] d, _ in
            guard let self, let d else { return }
            self.sink?.pressure(Pressure(hostNs: self.clock.now(), pa: d.pressure.floatValue * 1000))  // kPa to Pa
        }
    }

    func stop() {
        altimeter.stopRelativeAltitudeUpdates()
        DispatchQueue.main.async { [self] in
            manager?.stopUpdatingLocation(); manager = nil
            if #available(iOS 17.0, *) { (session as? CLBackgroundActivitySession)?.invalidate() }
            session = nil
        }
    }

    func persisted() {}

    func locationManagerDidChangeAuthorization(_ m: CLLocationManager) {
        let s = m.authorizationStatus
        guard s == .denied || s == .restricted else { return }
        queue.async { self.sink?.status("Not allowed. Without it the recording stops when the screen goes dark. Settings, Edgehold, Location.", from: self) }
    }

    func locationManager(_ m: CLLocationManager, didUpdateLocations all: [CLLocation]) {
        queue.async { [self] in
            for l in all where l.horizontalAccuracy >= 0 {
                func f(_ v: Double, _ ok: Bool) -> Float { ok ? Float(v) : .nan }  // Apple marks "unknown" with negative numbers
                sink?.fix(Fix(hostNs: clock.at(l.timestamp), lat: l.coordinate.latitude, lon: l.coordinate.longitude, alt: f(l.altitude, l.verticalAccuracy > 0),
                              speed: f(l.speed, l.speed >= 0), courseDeg: f(l.course, l.course >= 0), hAcc: Float(l.horizontalAccuracy),
                              vAcc: f(l.verticalAccuracy, l.verticalAccuracy > 0), speedAcc: f(l.speedAccuracy, l.speedAccuracy >= 0)))
            }
        }
    }

    func locationManager(_ m: CLLocationManager, didFailWithError error: Error) {}
}

/// The phone's own accelerometer and gyro as a sensor, for trying the recorder before any boot sensor exists. The phone in a pocket is not a boot:
/// the analysis will say that it found no left or right sensor. The raw file is still good.
final class PhoneMotion: SensorSource {
    let name = "This phone"
    let owesData = false
    private let queue: OperationQueue, clock: HostClock, manager = CMMotionManager()
    private weak var sink: SensorSink?
    private var id: UInt8 = 0, block: [Int16] = [], times: [Double] = [], index: UInt64 = 0
    private let epoch = UInt32.random(in: 1...UInt32.max)
    private static let rate = 100.0, per = 20, g = 9.80665
    private let head = StreamHead(id: 0, side: .none, place: .body, device: "iphone core motion", rateHz: rate, accRangeG: 16, accScale: 16 * g / 32768,
                                  gyroRangeDps: 2000, gyroScale: 2000 * .pi / 180 / 32768, resolutionNs: 1000)

    init(queue: DispatchQueue, clock: HostClock) {
        self.clock = clock
        self.queue = OperationQueue()
        self.queue.underlyingQueue = queue
    }

    func start(_ sink: SensorSink) {
        self.sink = sink
        guard manager.isDeviceMotionAvailable else { sink.status("No motion sensor", from: self); return }
        id = sink.attach(head, from: self)
        manager.deviceMotionUpdateInterval = 1 / Self.rate
        // Device motion gives accelerometer and gyro in one sample, already on one time. Its gyro has Apple's bias correction applied.
        manager.startDeviceMotionUpdates(to: queue) { [weak self] m, _ in if let m { self?.add(m) } }
        sink.status("Measuring", from: self)
    }

    private func add(_ m: CMDeviceMotion) {
        func count(_ v: Double, _ scale: Double) { block.append(Int16(max(-32768, min(32767, (v / scale).rounded())))) }
        // Apple counts gravity as pointing down: at rest gravity + userAcceleration is -1 g along up. A `.skr` reads +9.81 along up, so the sign turns.
        for v in [m.gravity.x + m.userAcceleration.x, m.gravity.y + m.userAcceleration.y, m.gravity.z + m.userAcceleration.z] { count(-v * Self.g, head.accScale) }
        for v in [m.rotationRate.x, m.rotationRate.y, m.rotationRate.z] { count(v, head.gyroScale!) }
        times.append(m.timestamp)
        guard times.count == Self.per else { return }
        let t0 = times[0]
        _ = sink?.imu(ImuBlock(stream: id, epoch: epoch, index0: index, devNs: Int64(t0 * 1e9), periodNs: 1e9 / Self.rate, hostNs: clock.now(), counts: block, offsetsUs: times.map { Int32(($0 - t0) * 1e6) }))
        index += UInt64(Self.per); block = []; times = []
    }

    func stop() { manager.stopDeviceMotionUpdates() }
    func persisted() {}
}
