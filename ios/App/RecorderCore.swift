// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import Foundation
import EdgeholdCore

/// Owns the recorder and the sensors. Everything here runs on `queue`, whatever the screen or the web page does: a page that hangs or crashes cannot stop a recording.
final class RecorderCore: @unchecked Sendable {
    struct Wanted: Equatable {
        var boots = false, phone = false, example = false, bands = false
        var real: Bool { boots || phone || bands }
        /// The example never plays beside a real sensor. The recorder enforces the same; here it keeps the switches honest.
        var settled: Wanted { var w = self; if real { w.example = false }; return w }
    }

    // Called on the main thread.
    var onStatus: @MainActor (String, String) -> Void = { _, _ in }
    var onRecording: @MainActor (Bool, String?) -> Void = { _, _ in }  // running, and a problem in words
    var onFinished: @MainActor () -> Void = {}
    var onReports: @MainActor ([(String, String)]) -> Void = { _ in }
    var onNearby: @MainActor (UUID, String) -> Void = { _, _ in }
    var onDetail: @MainActor (String) -> Void = { _ in }  // the system's own words for an error: for the log, never for the status line
    var savedBands: @Sendable () -> [BandBluetooth.Band] = { [] }

    private let queue = DispatchQueue(label: "edgehold.recorder", qos: .userInitiated), clock = HostClock()
    private var recorder: Recorder?, problem: String?, detail = ""
    private var timer: DispatchSourceTimer?, ticks = 0
    private var bands: BandBluetooth?, finder: BandBluetooth?, boots: BootBluetooth?, phone: PhoneMotion?, place: PlaceSource?, example: ReplaySource?

    private let folder: URL

    init(folder: URL) {
        self.folder = folder
        let c = clock
        do {
            let r = try Recorder(folder: folder, now: { c.now() })
            r.onStatus = { [weak self] name, text in DispatchQueue.main.async { self?.onStatus(name, text) } }
            r.onDetail = { [weak self] text in DispatchQueue.main.async { self?.onDetail(text) } }
            r.onFinished = { [weak self] in DispatchQueue.main.async { self?.onFinished() } }
            recorder = r
        } catch { problem = "This phone cannot store recordings. Is it full?"; detail = "\(error)" }
    }

    func with(_ work: @escaping @Sendable (Recorder) -> Void) { queue.async { if let r = self.recorder { work(r) } } }

    func start(_ w: Wanted) {
        queue.async { [self] in
            guard let r = recorder else { log(detail); return tell(false, problem) }
            do { try r.startDay() } catch { log("\(error)"); return tell(false, "Recording did not start. Is this phone full?") }
            r.event(Event(hostNs: clock.now(), kind: .runStart))
            use(w)
            timer?.cancel()
            let t = DispatchSource.makeTimerSource(queue: queue)
            t.schedule(deadline: .now() + 0.1, repeating: 0.1, leeway: .milliseconds(50))
            t.setEventHandler { [weak self] in self?.beat() }
            t.resume()
            timer = t
            tell(true, nil)
        }
    }

    func stop() {
        queue.async { [self] in
            timer?.cancel(); timer = nil
            recorder?.event(Event(hostNs: clock.now(), kind: .runEnd))
            recorder?.stopDay()
            use(Wanted())
            tell(false, nil)
        }
    }

    func change(_ w: Wanted) { queue.async { if self.recorder?.recording == true { self.use(w) } } }
    func review() { with { $0.review() } }
    func mountChanged() { let c = clock; with { $0.event(Event(hostNs: c.now(), kind: .mountChanged)) } }

    /// Lists bands near the phone while the setup screen is open.
    func look(_ on: Bool) {
        queue.async { [self] in
            if !on { finder?.stop(); finder = nil; return }
            guard finder == nil else { return }
            let f = BandBluetooth(queue: queue, clock: clock, recorder: nil, bands: [], logs: nil)
            f.onFound = { [weak self] id, name in self?.nearby(id, name) }
            finder = f
            f.start()
        }
    }

    private func nearby(_ id: UUID, _ name: String) { DispatchQueue.main.async { self.onNearby(id, name) } }
    private func reports(_ l: [(String, String)]) { DispatchQueue.main.async { self.onReports(l) } }
    private func log(_ words: String) { DispatchQueue.main.async { self.onDetail(words) } }
    private func tell(_ on: Bool, _ words: String?) { DispatchQueue.main.async { self.onRecording(on, words) } }

    private func beat() {
        example?.step()
        bands?.step()
        ticks += 1
        guard ticks % 20 == 0, let r = recorder else { return }
        let before = r.failure
        r.tick()
        if let b = bands { b.flush(); let l = b.reports; reports(l) }
        if r.failure != before { tell(true, r.failure) }
    }

    private func use(_ w: Wanted) {
        guard let r = recorder else { return }
        let w = w.settled
        if !w.example, let s = example { r.remove(s); example = nil }  // before the first real sensor, which would end it anyway
        // Location first: it gives speed, and it is what keeps the app alive with the screen off. An example needs neither.
        if w.real, place == nil { let s = PlaceSource(queue: queue, clock: clock); place = s; r.add(s) }
        if !w.real, let s = place { r.remove(s); place = nil }
        if w.boots, boots == nil { let b = BootBluetooth(queue: queue, clock: clock, recorder: r); boots = b; b.start() }
        if !w.boots, let b = boots { b.stop(); boots = nil }
        if w.bands, bands == nil { let b = BandBluetooth(queue: queue, clock: clock, recorder: r, bands: savedBands(), logs: folder.appendingPathComponent("raw", isDirectory: true)); bands = b; b.start() }
        if !w.bands, let b = bands { b.stop(); bands = nil }
        if w.phone, phone == nil { let s = PhoneMotion(queue: queue, clock: clock); phone = s; r.add(s) }
        if !w.phone, let s = phone { r.remove(s); phone = nil }
        if w.example, example == nil, let u = Bundle.main.url(forResource: "example", withExtension: "skr", subdirectory: "Web"), let d = try? Data(contentsOf: u) {
            let c = clock
            if let s = try? ReplaySource(d, now: { c.now() }) { example = s; r.add(s) }
        }
    }
}
