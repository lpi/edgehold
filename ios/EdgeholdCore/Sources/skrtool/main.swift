import Foundation
import EdgeholdCore

// skrtool copy IN OUT     read every chunk into Swift values and write them again: a good file must come out with the same bytes
// skrtool info IN
// skrtool play IN FOLDER  play a recording through the fake sensor and the recorder, on a clock that runs fast, with Review tapped at the end
let a = CommandLine.arguments
guard a.count >= 3, let d = FileManager.default.contents(atPath: a[2]) else { print("usage: skrtool copy IN OUT | skrtool info IN | skrtool play IN FOLDER"); exit(2) }
do {
    let f = try SkrFile(d)
    if a[1] == "play", a.count == 4 {
        var t = HostClock().now()
        let r = try Recorder(folder: URL(fileURLWithPath: a[3]), now: { t }), s = try ReplaySource(d, now: { t })
        try r.startDay(); r.add(s)
        while !s.finished { t += 100_000_000; s.step(); r.tick() }
        r.review(); r.stopDay()
        for f in r.finished() { print(f.part.name, f.part.size) }
        exit(0)
    }
    if a[1] == "copy", a.count == 4 {
        var o = Chunk.magic
        for c in f.chunks { o.append(try c.encoded()) }
        try o.write(to: URL(fileURLWithPath: a[3]))
    }
    print("\(f.chunks.count) chunks, \(f.badBytes) bad bytes, \(f.head?.streams.count ?? 0) streams")
} catch { print("error: \(error)"); exit(1) }
