import Foundation
import AVFoundation
import AudioToolbox

struct NoteEvent {
    let frame: Int64
    let key: UInt8
    let velocity: UInt8
}
enum RenderError: Error { case usage, invalidLine(Int), noEvents, offlineRender }
let sampleRate = 44100.0
let block: AVAudioFrameCount = 2048
func render() throws {
    guard CommandLine.arguments.count == 3 else { throw RenderError.usage }
    let text = try String(contentsOfFile: CommandLine.arguments[1], encoding: .utf8)
    var events = [NoteEvent]()
    for (i, line) in text.split(whereSeparator: { $0.isNewline }).enumerated() {
        let columns = line.split(separator: "\t")
        guard columns.count == 4, let start = Double(columns[0]), let end = Double(columns[1]),
              let key = UInt8(columns[2]), let velocity = UInt8(columns[3]),
              start >= 0, end > start, key < 128, velocity > 0, velocity < 128 else {
            throw RenderError.invalidLine(i + 1)
        }
        events.append(NoteEvent(frame: Int64((start * sampleRate).rounded()), key: key, velocity: velocity))
        events.append(NoteEvent(frame: Int64((end * sampleRate).rounded()), key: key, velocity: 0))
    }
    events.sort { $0.frame != $1.frame ? $0.frame < $1.frame : $0.velocity < $1.velocity }
    guard let last = events.last else { throw RenderError.noEvents }
    let total = last.frame + Int64(sampleRate * 2.1)
    let engine = AVAudioEngine()
    let piano = AVAudioUnitSampler()
    let format = AVAudioFormat(standardFormatWithSampleRate: sampleRate, channels: 2)!
    engine.attach(piano)
    engine.connect(piano, to: engine.mainMixerNode, format: format)
    try engine.enableManualRenderingMode(.offline, format: format, maximumFrameCount: block)
    let bank = URL(fileURLWithPath: "/System/Library/Components/CoreAudio.component/Contents/Resources/gs_instruments.dls")
    try piano.loadSoundBankInstrument(at: bank, program: 0, bankMSB: UInt8(kAUSampler_DefaultMelodicBankMSB), bankLSB: 0)
    try engine.start()
    let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: block)!
    let outURL = URL(fileURLWithPath: CommandLine.arguments[2])
    let file = try AVAudioFile(forWriting: outURL, settings: [
        AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: sampleRate,
        AVNumberOfChannelsKey: 2, AVLinearPCMBitDepthKey: 32,
        AVLinearPCMIsFloatKey: true, AVLinearPCMIsBigEndianKey: false,
        AVLinearPCMIsNonInterleaved: false
    ])
    var index = 0
    while engine.manualRenderingSampleTime < total {
        let frame = engine.manualRenderingSampleTime
        while index < events.count && events[index].frame <= frame {
            let event = events[index]
            if event.velocity > 0 { piano.startNote(event.key, withVelocity: event.velocity, onChannel: 0) }
            else { piano.stopNote(event.key, onChannel: 0) }
            index += 1
        }
        let next = index < events.count ? events[index].frame : total
        let count = AVAudioFrameCount(min(next - frame, Int64(block)))
        switch try engine.renderOffline(count, to: buffer) {
        case .success: try file.write(from: buffer)
        case .cannotDoInCurrentContext: continue
        default: throw RenderError.offlineRender
        }
    }
    engine.stop()
    print("\(events.count/2) notes · \(file.length) frames · \(sampleRate) Hz")
}
do { try render() } catch {
    fputs("piano-render input.tsv output.wav — \(error)\n", stderr)
    exit(1)
}
