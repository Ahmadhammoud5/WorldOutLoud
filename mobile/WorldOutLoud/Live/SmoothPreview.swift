@preconcurrency import AVFoundation
import CoreImage
import ImageIO
import UIKit
import Vision

/// Smooth, privacy-protected supervisor preview drawn locally from the camera (web services/smoothPreview.ts).
///
/// Every displayed frame is drawn and masked in ONE synchronous step on a private queue, so unmasked camera pixels
/// never leave this type:
///   1. faces found in THIS frame by Apple Vision (on-device, part of iOS; no model is downloaded or added),
///   2. the server's latest full redaction regions (YuNet + pose heads; covers small, profile and partly hidden faces
///      Vision misses), widened according to their age,
/// all covered by the same irreversible privacy blur as stored images (`privacyBlur`: a box keeps at most `blurCells`
/// colour averages across, smoothly enlarged, with a soft fade outside the box only; solid grey if it cannot be made;
/// backend privacy.blur_regions, web blurBox). Fail closed: if Vision fails, or the server regions are missing, failed or older than
/// `mosaicMaxAge`, nothing new is published and the caller falls back to the server-redacted preview. When the
/// server regions are older than `maxServerAge` (camera moving faster than the server face check), the frame is shown
/// reduced to `mosaicBlocks` across and smoothly enlarged (a heavy whole-view blur) with on-device faces blurred on top. This is a display aid only: stored, served and AI
/// images keep the server's redaction. Automatic face detection cannot guarantee every face is covered.
final class SmoothPreviewRenderer: @unchecked Sendable {
    struct Stats: Equatable, Sendable {
        var fps = 0, faces = 0, mosaic = 0
        var detectMs = 0.0, loopMs = 0.0, serverAgeMs = 0.0
        var state = "off"
        /// Camera motion between the server-checked frame and the shown one (web stats.motion).
        var motion = "not measured"
    }
    struct Mask: Equatable, Sendable { let rect: CGRect }
    static let maxServerAge: TimeInterval = 1.5
    static let mosaicMaxAge: TimeInterval = 6
    static let mosaicBlocks: CGFloat = 16
    static let facePad: CGFloat = 0.35
    static let maskColor = CGColor(red: 0x6e / 255, green: 0x6e / 255, blue: 0x6e / 255, alpha: 1)   // safe fallback only
    static let blurCells: CGFloat = 4
    static let blurFeather: CGFloat = 0.15

    private final class Buffer: @unchecked Sendable { let value: CVPixelBuffer; init(_ value: CVPixelBuffer) { self.value = value } }
    private let lock = NSLock()
    private let queue = DispatchQueue(label: "org.worldoutloud.preview", qos: .userInitiated)
    private let context = CIContext(options: [.cacheIntermediates: false])
    private var enabled = false
    private var busy = false
    private var lastOffer: TimeInterval = 0
    private var serverBoxes: [[Double]] = []
    private var serverAt: TimeInterval = 0
    /// Grey 80×45 thumbnail of the frame the server checked (follows camera motion); never kept beyond the next.
    private var serverThumb: [UInt8]?
    private var serverToken = 0
    private var shownTimes: [TimeInterval] = []
    private var mosaicTimes: [TimeInterval] = []
    private var lastStatsAt: TimeInterval = 0
    var maxFps: Double = 12
    var maxDimension: CGFloat = 720
    /// Main-queue delivery of each masked frame (nil image: preview not available, stats only).
    var onFrame: (@MainActor @Sendable (UIImage?, Stats) -> Void)?

    func setEnabled(_ value: Bool) {
        lock.withLock { enabled = value; if !value { serverBoxes = []; serverAt = 0; serverThumb = nil } }
        if !value { deliver(nil, Stats(state: "off")) }
    }
    /// Latest server privacy result. `boxes` nil (privacy failed or missing) stops the local preview at once.
    /// `jpeg`: the exact frame those regions belong to; its grey thumbnail lets the boxes follow camera motion.
    func setServer(boxes: [[Double]]?, jpeg: Data? = nil) {
        let now = ProcessInfo.processInfo.systemUptime
        let token: Int = lock.withLock {
            serverToken += 1; serverThumb = nil
            if let boxes { serverBoxes = boxes.filter { $0.count == 4 && $0.allSatisfy(\.isFinite) }; serverAt = now }
            else { serverBoxes = []; serverAt = 0 }
            return serverToken
        }
        guard boxes != nil, let jpeg else { return }
        queue.async { [weak self] in
            guard let self else { return }
            let thumb = LiveMotionEstimate.thumb(jpeg: jpeg)
            self.lock.withLock { if self.serverToken == token { self.serverThumb = thumb } }
        }
    }

    /// Called on the camera frame queue for every captured buffer; cheap when not due (no copy, no work).
    func offer(_ buffer: CVPixelBuffer, uptime: TimeInterval) {
        let due: Bool = lock.withLock {
            guard enabled, !busy, uptime - lastOffer >= 1 / maxFps - 0.004 else { return false }
            busy = true; lastOffer = uptime; return true
        }
        guard due else { return }
        let box = Buffer(buffer)
        queue.async { [weak self] in
            guard let self else { return }
            autoreleasepool { self.render(box.value) }
            self.lock.withLock { self.busy = false }
        }
    }

    private func render(_ buffer: CVPixelBuffer) {
        let started = ProcessInfo.processInfo.systemUptime
        let (boxes, at, active, reference) = lock.withLock { (serverBoxes, serverAt, enabled, serverThumb) }
        guard active else { return }
        let age = at > 0 ? started - at : .infinity
        var stats = Stats(state: "live")
        stats.serverAgeMs = age.isFinite ? (age * 1000).rounded() : -1
        guard age <= Self.mosaicMaxAge else { stats.state = "waiting for server regions"; deliver(nil, stats); return }
        let source = CIImage(cvPixelBuffer: buffer)
        let scale = min(1, maxDimension / max(source.extent.width, source.extent.height))
        let scaled = source.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        guard let frame = context.createCGImage(scaled, from: scaled.extent) else { stats.state = "draw failed"; deliver(nil, stats); return }
        let width = CGFloat(frame.width), height = CGFloat(frame.height)
        // On-device faces in THIS frame (Vision: normalized, origin bottom-left).
        let detectStarted = ProcessInfo.processInfo.systemUptime
        let request = VNDetectFaceRectanglesRequest()
        do { try VNImageRequestHandler(cgImage: frame, orientation: .up, options: [:]).perform([request]) }
        catch { stats.state = "detector error"; deliver(nil, stats); return }   // fail closed: nothing unmasked is shown
        let faces = (request.results ?? []).map(\.boundingBox)
        stats.detectMs = ((ProcessInfo.processInfo.systemUptime - detectStarted) * 10_000).rounded() / 10
        stats.faces = faces.count
        // Follow camera motion (web measureMotion): move the server regions with a reliable global shift; a different
        // view the server has not checked yet is shown as a mosaic.
        var shift = (dx: 0.0, dy: 0.0), followed = false, sceneCut = false
        if let reference, let current = LiveMotionEstimate.thumb(image: frame) {
            let estimate = LiveMotionEstimate.shift(from: reference, to: current)
            sceneCut = LiveMotionEstimate.sceneCut(estimate)
            followed = LiveMotionEstimate.followed(estimate)
            if followed { shift = (Double(estimate.dx) / Double(LiveMotionEstimate.width), Double(estimate.dy) / Double(LiveMotionEstimate.height)) }
            stats.motion = sceneCut ? "different view: mosaic" : "\(followed ? "followed" : "not followed") (shift \(estimate.dx),\(estimate.dy); residual \(Int(estimate.error.isFinite ? estimate.error : -1)))"
        }
        let mosaic = age > Self.maxServerAge || sceneCut
        let masks = Self.masks(faces: faces, server: mosaic ? [] : boxes, serverAge: age, mosaic: mosaic, width: width, height: height,
                               shift: shift, followed: followed)
        guard let bitmap = CGContext(data: nil, width: frame.width, height: frame.height, bitsPerComponent: 8, bytesPerRow: 0,
                                     space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
            stats.state = "draw failed"; deliver(nil, stats); return
        }
        let bounds = CGRect(x: 0, y: 0, width: width, height: height)
        if mosaic, let tiny = Self.downsample(frame, blocks: Self.mosaicBlocks) {
            bitmap.interpolationQuality = .high   // smooth enlargement: a heavy blur, same information as blocks
            bitmap.draw(tiny, in: bounds)
        } else if mosaic {
            bitmap.setFillColor(Self.maskColor); bitmap.fill(bounds)
        } else {
            bitmap.draw(frame, in: bounds)
        }
        Self.privacyBlur(masks.map(\.rect), in: bitmap)
        guard let output = bitmap.makeImage() else { stats.state = "draw failed"; deliver(nil, stats); return }
        let now = ProcessInfo.processInfo.systemUptime
        let (fps, mosaicCount): (Int, Int) = lock.withLock {
            shownTimes = shownTimes.filter { now - $0 < 1 } + [now]
            mosaicTimes = mosaicTimes.filter { now - $0 < 1 } + (mosaic ? [now] : [])
            return (shownTimes.count, mosaicTimes.count)
        }
        stats.fps = fps; stats.mosaic = mosaicCount
        stats.loopMs = ((now - started) * 10_000).rounded() / 10
        deliver(UIImage(cgImage: output), stats)
    }

    /// Mask rectangles in bitmap coordinates (origin bottom-left). Device faces are padded (web facePad, more above
    /// for hair and forehead); in mosaic mode they are enlarged further. Server boxes (normalized xyxy, origin
    /// top-left) widen with their age: 0.15 + 0.5 × min(1, age / 1 s) of their size on each side.
    static func masks(faces: [CGRect], server: [[Double]], serverAge: TimeInterval, mosaic: Bool, width: CGFloat, height: CGFloat,
                      shift: (dx: Double, dy: Double) = (0, 0), followed: Bool = false) -> [Mask] {
        var result: [Mask] = []
        for face in faces {
            let w = face.width * width, h = face.height * height, x = face.minX * width, y = face.minY * height
            if mosaic {
                result.append(Mask(rect: CGRect(x: x - w * 0.5, y: y - h * 0.6, width: w * 2, height: h * 2.2)))
            } else {
                let padX = w * facePad, padY = h * facePad
                result.append(Mask(rect: CGRect(x: x - padX, y: y - padY, width: w + 2 * padX, height: h + 2.3 * padY)))
            }
        }
        // Web serverGrow: less widening when camera motion is followed.
        let age = min(1, max(0, serverAge))
        let grow = CGFloat(followed ? 0.1 + 0.2 * age : 0.15 + 0.5 * age)
        for box in server where box.count == 4 {
            let x1 = CGFloat(box[0] + shift.dx) * width, x2 = CGFloat(box[2] + shift.dx) * width
            let top = CGFloat(box[1] + shift.dy) * height, bottom = CGFloat(box[3] + shift.dy) * height
            let w = x2 - x1, h = bottom - top
            guard w > 0, h > 0 else { continue }
            // Flip from top-left to bottom-left origin.
            let y = height - bottom
            result.append(Mask(rect: CGRect(x: x1 - w * grow, y: y - h * grow, width: w * (1 + 2 * grow), height: h * (1 + 2 * grow))))
        }
        return result
    }
    /// Irreversibly blurs each rect (bitmap coordinates, origin bottom-left) of `context` in place; returns how many
    /// were blurred. Inside a box only a smooth enlargement of at most `blurCells` x `blurCells` colour averages remains
    /// (no deblurring can restore detail that is not kept). A soft fade lies OUTSIDE the box only; the box itself is
    /// redrawn opaque. A box that cannot be blurred is filled with `maskColor` (never left unprotected). Boxes that
    /// overlap an already blurred box read the blurred pixels, so a smaller box never re-exposes finer detail.
    @discardableResult
    static func privacyBlur(_ rects: [CGRect], in context: CGContext) -> Int {
        let bounds = CGRect(x: 0, y: 0, width: context.width, height: context.height)
        var snapshot: CGImage?, done: [CGRect] = [], blurred = 0
        let sRGB = CGColorSpace(name: CGColorSpace.sRGB) ?? CGColorSpaceCreateDeviceRGB()
        for rect in rects {
            let box = rect.integral.intersection(bounds)
            guard !box.isNull, box.width >= 1, box.height >= 1 else { continue }
            let side = max(box.width, box.height), pad = max(2, (side * blurFeather).rounded())
            let region = box.insetBy(dx: -2 * pad, dy: -2 * pad).intersection(bounds)
            if snapshot == nil || done.contains(where: { $0.intersects(region) }) { snapshot = context.makeImage() }
            let cell = side / blurCells
            let cw = max(1, Int((region.width / cell).rounded())), ch = max(1, Int((region.height / cell).rounded()))
            // CGImage cropping uses a top-left origin; the bitmap context a bottom-left one.
            guard let crop = snapshot?.cropping(to: CGRect(x: region.minX, y: bounds.height - region.maxY, width: region.width, height: region.height)),
                  let small = CGContext(data: nil, width: cw, height: ch, bitsPerComponent: 8, bytesPerRow: 0, space: sRGB,
                                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
                context.setFillColor(maskColor); context.fill(box); done.append(region); continue
            }
            small.interpolationQuality = .high
            small.draw(crop, in: CGRect(x: 0, y: 0, width: cw, height: ch))   // the only information kept
            guard let tiny = small.makeImage() else { context.setFillColor(maskColor); context.fill(box); done.append(region); continue }
            context.saveGState()
            context.interpolationQuality = .high
            if let fade = featherMask(region: region, box: box, pad: pad) {
                context.clip(to: region, mask: fade)
                context.draw(tiny, in: region)
            }
            context.restoreGState()
            context.saveGState()
            context.interpolationQuality = .high
            context.clip(to: box)
            context.draw(tiny, in: region)   // the box itself: opaque blurred pixels only
            context.restoreGState()
            done.append(region); blurred += 1
        }
        return blurred
    }
    /// Grey alpha mask over `region` (rows top to bottom): 1 inside `box`, a smoothstep fade to 0 over 1.5 x `pad` outside.
    static func featherMask(region: CGRect, box: CGRect, pad: CGFloat) -> CGImage? {
        let w = max(1, Int(min(64, region.width).rounded(.up))), h = max(1, Int(min(64, region.height).rounded(.up)))
        let px = region.width / CGFloat(w), py = region.height / CGFloat(h), reach = 1.5 * pad
        var pixels = [UInt8](repeating: 0, count: w * h)
        for row in 0..<h {
            let y = region.maxY - (CGFloat(row) + 0.5) * py
            let dy = max(box.minY - y, y - box.maxY, 0)
            for column in 0..<w {
                let x = region.minX + (CGFloat(column) + 0.5) * px
                let dx = max(box.minX - x, x - box.maxX, 0)
                let t = min(1, (dx * dx + dy * dy).squareRoot() / reach)
                pixels[row * w + column] = UInt8(((1 - t * t * (3 - 2 * t)) * 255).rounded())
            }
        }
        guard let provider = CGDataProvider(data: Data(pixels) as CFData) else { return nil }
        return CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 8, bytesPerRow: w, space: CGColorSpaceCreateDeviceGray(),
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.none.rawValue), provider: provider, decode: nil,
                       shouldInterpolate: true, intent: .defaultIntent)
    }
    private static func downsample(_ image: CGImage, blocks: CGFloat) -> CGImage? {
        let block = max(8, min(CGFloat(image.width), CGFloat(image.height)) / blocks)
        let w = max(1, Int((CGFloat(image.width) / block).rounded())), h = max(1, Int((CGFloat(image.height) / block).rounded()))
        guard let small = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                                    space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        small.interpolationQuality = .medium
        small.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
        return small.makeImage()
    }
    private func deliver(_ image: UIImage?, _ stats: Stats) {
        guard let onFrame else { return }
        let now = ProcessInfo.processInfo.systemUptime
        let report = image != nil || lock.withLock { () -> Bool in
            // Without an image only state changes are worth a main-thread hop (twice a second at most).
            if now - lastStatsAt < 0.5 { return false }; lastStatsAt = now; return true
        }
        guard report else { return }
        Task { @MainActor in onFrame(image, stats) }
    }
}

/// Global camera shift between two grey 80×45 thumbnails (port of web smoothPreview estimateShift): content at p
/// moved to p + (dx, dy). Thumbnails are grey levels only; nothing beyond them is kept.
enum LiveMotionEstimate {
    static let width = 80, height = 45
    static let motionMaxError = 20.0, sceneCutError = 30.0
    struct Estimate: Equatable { let dx: Int; let dy: Int; let error: Double; let still: Double }

    /// Mean absolute difference of `b` against `a` shifted by (dx, dy); infinity below 60 % overlap.
    static func difference(_ a: [UInt8], _ b: [UInt8], dx: Int, dy: Int) -> Double {
        var sum = 0, count = 0
        let x0 = max(0, dx), x1 = min(width, width + dx), y0 = max(0, dy), y1 = min(height, height + dy)
        if x0 < x1 && y0 < y1 {
            for y in y0..<y1 {
                let row = y * width, rowA = (y - dy) * width - dx
                for x in x0..<x1 { sum += abs(Int(b[row + x]) - Int(a[rowA + x])); count += 1 }
            }
        }
        return Double(count) >= 0.6 * Double(width * height) ? Double(sum) / Double(count) : .infinity
    }
    static func shift(from before: [UInt8], to after: [UInt8]) -> Estimate {
        guard before.count == width * height, after.count == width * height else { return Estimate(dx: 0, dy: 0, error: .infinity, still: .infinity) }
        let still = difference(before, after, dx: 0, dy: 0)
        var best = (dx: 0, dy: 0, error: still)
        for dy in stride(from: -8, through: 8, by: 2) { for dx in stride(from: -16, through: 16, by: 2) {
            let error = difference(before, after, dx: dx, dy: dy); if error < best.error { best = (dx, dy, error) }
        } }
        let coarse = best
        for dy in (coarse.dy - 1)...(coarse.dy + 1) { for dx in (coarse.dx - 1)...(coarse.dx + 1) {
            let error = difference(before, after, dx: dx, dy: dy); if error < best.error { best = (dx, dy, error) }
        } }
        return Estimate(dx: best.dx, dy: best.dy, error: best.error, still: still)
    }
    /// A different view (fast turn): its pixels have not been checked by the server yet.
    static func sceneCut(_ e: Estimate) -> Bool { !e.error.isFinite || (e.error > sceneCutError && e.error > 0.7 * e.still) }
    /// The shift is trusted: residual small, or at most half of the unshifted residual.
    static func followed(_ e: Estimate) -> Bool { !sceneCut(e) && (e.error <= motionMaxError || e.error <= 0.5 * e.still) }

    /// Grey thumbnail of an image (rows top to bottom).
    static func thumb(image: CGImage) -> [UInt8]? {
        var pixels = [UInt8](repeating: 0, count: width * height)
        let drawn: Bool = pixels.withUnsafeMutableBytes { raw in
            guard let context = CGContext(data: raw.baseAddress, width: width, height: height, bitsPerComponent: 8, bytesPerRow: width,
                                          space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return false }
            context.interpolationQuality = .medium
            context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
            return true
        }
        return drawn ? pixels : nil
    }
    static func thumb(jpeg: Data) -> [UInt8]? {
        guard let source = CGImageSourceCreateWithData(jpeg as CFData, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true,
                                                                          kCGImageSourceThumbnailMaxPixelSize: 320] as CFDictionary) else { return nil }
        return thumb(image: image)
    }
}
