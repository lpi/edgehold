// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import Combine
import Foundation

/// What the buttons and the status line see. The work is in RecorderCore.
@MainActor
final class RecorderModel: ObservableObject {
    static let shared = RecorderModel()

    @Published private(set) var recording = false
    @Published private(set) var line = ""
    @Published private(set) var status: [String: String] = [:]
    @Published var wanted: RecorderCore.Wanted { didSet { if wanted != wanted.settled { wanted = wanted.settled; return }; keep(); core.change(wanted) } }
    struct Nearby: Identifiable { let id: UUID, name: String }
    @Published private(set) var nearby: [Nearby] = []
    @Published private(set) var reports: [String: String] = [:]
    let page = ReviewPageModel()
    private let core: RecorderCore, store = UserDefaults.standard
    private var problem: String?

    private init() {
        core = RecorderCore(folder: FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("recordings", isDirectory: true))
        // The example is off until somebody switches it on under Sensors: otherwise drawn turns would become the skier's first run.
        wanted = RecorderCore.Wanted(boots: store.bool(forKey: "boots"), phone: store.bool(forKey: "phone"), example: store.bool(forKey: "example"), bands: store.bool(forKey: "bands-on")).settled
        let c = core
        page.recorder = { c.with($0) }
        core.onStatus = { [weak self] name, text in self?.status[name] = text; self?.show() }
        core.onDetail = { [weak self] text in self?.page.note(text) }
        core.savedBands = { BandStore.forRadio() }
        core.onReports = { [weak self] l in self?.reports = Dictionary(l) { $1 } }
        core.onNearby = { [weak self] id, name in self?.nearby.append(Nearby(id: id, name: name)) }
        core.onFinished = { [weak self] in self?.page.newRecordings() }
        core.onRecording = { [weak self] on, words in
            guard let self else { return }
            recording = on; problem = words
            if !on { status = [:] }
            show()
        }
    }

    func start() {
        guard wanted.real || wanted.example else { problem = "Choose a sensor first: Sensors, or the Band test tab."; show(); return }
        store.set(true, forKey: "recording"); core.start(wanted)
    }
    func stop() { store.set(false, forKey: "recording"); core.stop() }
    func review() { core.review() }
    func mountChanged() { core.mountChanged() }

    func lookForBands(_ on: Bool) { if on { nearby = [] }; core.look(on) }

    /// Raw band files with their reports, and the recordings, newest first.
    func exportFiles() -> [URL] {
        let d = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("recordings", isDirectory: true)
        let all = [d.appendingPathComponent("raw", isDirectory: true), d].flatMap { (try? FileManager.default.contentsOfDirectory(at: $0, includingPropertiesForKeys: nil)) ?? [] }
        return all.filter { ["csv", "txt", "skr"].contains($0.pathExtension) }.sorted { $0.lastPathComponent > $1.lastPathComponent }
    }

    /// The app was killed or updated while recording: go on without asking. The boots still hold what was missed.
    func resumeAfterLaunch() { if store.bool(forKey: "recording") { start() } }

    private func keep() { store.set(wanted.boots, forKey: "boots"); store.set(wanted.phone, forKey: "phone"); store.set(wanted.example, forKey: "example"); store.set(wanted.bands, forKey: "bands-on") }

    private func show() {
        let s = status.sorted { $0.key < $1.key }.map { "\($0.key): \($0.value)" }
        line = problem ?? (recording ? (s.isEmpty ? "Recording" : s.joined(separator: "\n")) : "")
    }
}
