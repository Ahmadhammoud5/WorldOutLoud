@preconcurrency import AVFoundation
import Foundation

extension AudioRecordingLimits {
    static var settings: [String: Any] { [
        AVFormatIDKey: kAudioFormatMPEG4AAC,
        AVSampleRateKey: 16_000.0, AVNumberOfChannelsKey: 1,
        AVEncoderBitRateKey: 32_000, AVEncoderAudioQualityKey: AVAudioQuality.high.rawValue
    ] }

    static func validate(_ url: URL) throws -> VoiceRecording {
        do {
            // Read current filesystem attributes: URL resource values may cache
            // the size from Stop and miss later replacement or corruption.
            let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
            guard attributes[.type] as? FileAttributeType == .typeRegular,
                  let number = attributes[.size] as? NSNumber,
                  let size = Int(exactly: number.int64Value), size > 0,
                  url.pathExtension.lowercased() == "m4a" else { throw VoiceError.invalidFile }
            guard size <= maxBytes else { throw VoiceError.size }
            let file = try AVAudioFile(forReading: url)
            guard file.fileFormat.streamDescription.pointee.mFormatID == kAudioFormatMPEG4AAC,
                  file.fileFormat.channelCount == 1, file.length > 0,
                  file.processingFormat.sampleRate.isFinite, file.processingFormat.sampleRate > 0 else {
                throw VoiceError.invalidFile
            }
            let duration = Double(file.length) / file.processingFormat.sampleRate
            guard duration.isFinite, duration > 0 else { throw VoiceError.invalidFile }
            guard duration <= maxDuration else { throw VoiceError.duration }
            guard let buffer = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: 4096) else {
                throw VoiceError.invalidFile
            }
            // Decode the bounded file, not just its header, to reject corrupt/truncated audio.
            var decoded: AVAudioFramePosition = 0
            while file.framePosition < file.length {
                try file.read(into: buffer)
                guard buffer.frameLength > 0 else { throw VoiceError.invalidFile }
                decoded += AVAudioFramePosition(buffer.frameLength)
            }
            guard decoded == file.length else { throw VoiceError.invalidFile }
            return VoiceRecording(fileURL: url, duration: duration, sizeBytes: size, mimeType: "audio/mp4")
        } catch let error as VoiceError { throw error }
        catch { throw VoiceError.invalidFile }
    }
}
