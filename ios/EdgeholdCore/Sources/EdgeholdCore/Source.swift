import Foundation

/// Anything that measures: a boot recorder, a watch, this phone, or a file played back. All of them call the sink on the recorder's queue.
///
/// Rule for every source that keeps its own copy: call it safe only in `persisted()`. The recorder calls that after the file has reached the disk, never before.
public protocol SensorSource: AnyObject {
    /// Name for the status line.
    var name: String { get }
    func start(_ sink: SensorSink)
    func stop()
    /// The current file is about to end: hand over now what is still being worked on. `last`: the recording ends as well.
    func flush(last: Bool)
    /// True for a recording that is only played back. Its files say `source: example`, so that nobody takes them for skiing.
    var isExample: Bool { get }
    /// Everything handed to the sink before this call is on disk now.
    func persisted()
    /// True while the source still holds data that has not been handed over: recordings are marked as waiting.
    var owesData: Bool { get }
}

extension SensorSource {
    public func flush(last: Bool) {}
    public var isExample: Bool { false }
}

public protocol SensorSink: AnyObject {
    /// Announce a stream before its first block. The sink gives the number to use as `stream`. The same device keeps its number; new scales start a new file.
    func attach(_ head: StreamHead, from: SensorSource) -> UInt8
    /// False means the block was NOT stored; the source must not count it as handed over.
    func imu(_ b: ImuBlock) -> Bool
    func beat(_ b: Beat)
    func fix(_ f: Fix)
    func pressure(_ p: Pressure)
    func event(_ e: Event)
    func status(_ text: String, from: SensorSource)
}
