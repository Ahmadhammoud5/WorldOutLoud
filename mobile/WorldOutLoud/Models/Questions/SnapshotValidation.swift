import Foundation
import ImageIO

struct SnapshotValidation {
    static let maxBytes = 10 * 1024 * 1024
    static let maxPixels = 20_000_000
    static let maxAge: TimeInterval = 5 // Local policy, not a backend freshness guarantee.

    static func question(_ text: String) throws -> String {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard text.unicodeScalars.count <= 2000, !trimmed.isEmpty else { throw AskError.question }
        return trimmed
    }

    static func frame(_ frame: CameraFrame, now: Date) throws {
        let age = now.timeIntervalSince(frame.receivedAt)
        guard age.isFinite, age >= 0, age <= maxAge else { throw AskError.staleFrame }
        try image(frame)
    }

    static func image(_ frame: CameraFrame) throws {
        guard !frame.jpegData.isEmpty else { throw AskError.invalidImage }
        guard frame.jpegData.count <= maxBytes else { throw AskError.imageSize }
        guard frame.width > 0, frame.height > 0 else { throw AskError.invalidImage }
        guard frame.width <= maxPixels / frame.height else { throw AskError.pixels }
        guard let source = CGImageSourceCreateWithData(frame.jpegData as CFData, nil),
              CGImageSourceGetType(source) as String? == "public.jpeg",
              let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
              let width = properties[kCGImagePropertyPixelWidth] as? Int,
              let height = properties[kCGImagePropertyPixelHeight] as? Int,
              width == frame.width, height == frame.height else { throw AskError.invalidImage }
    }
}
