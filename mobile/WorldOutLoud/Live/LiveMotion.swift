import CoreMotion
import Foundation

/// Phone motion sensor for obstacle awareness (web services/deviceMotion.ts).
///
/// A plain white wall filling the view cannot be told apart from a ceiling or the floor by the image alone; the
/// camera's tilt can. Only two numbers per sample leave the phone: camera elevation (degrees) and whether the phone
/// is moving. Raw device motion needs no permission prompt on iOS; absent sensors simply give no reading.
final class LiveMotionSensor: @unchecked Sendable {
    struct Reading: Equatable, Sendable { var pitch: Double?; var moving: Bool? }
    private let manager = CMMotionManager()
    private let queue = OperationQueue()
    private let lock = NSLock()
    private var gravityZ: Double?
    private var orientedAt: TimeInterval = 0
    private var samples: [(t: TimeInterval, g: Double)] = []
    private(set) var available: Bool

    init() {
        available = manager.isDeviceMotionAvailable
        queue.maxConcurrentOperationCount = 1
        queue.qualityOfService = .utility
    }
    func start() {
        guard manager.isDeviceMotionAvailable, !manager.isDeviceMotionActive else { return }
        manager.deviceMotionUpdateInterval = 1.0 / 30
        manager.startDeviceMotionUpdates(to: queue) { [weak self] motion, _ in
            guard let self, let motion else { return }
            let t = ProcessInfo.processInfo.systemUptime
            // Acceleration including gravity, as the web reads accelerationIncludingGravity (m/s²).
            let a = motion.gravity, u = motion.userAcceleration
            let g = ((a.x + u.x) * (a.x + u.x) + (a.y + u.y) * (a.y + u.y) + (a.z + u.z) * (a.z + u.z)).squareRoot() * 9.81
            self.lock.withLock {
                self.gravityZ = a.z; self.orientedAt = t
                self.samples.append((t, g))
                while let first = self.samples.first, t - first.t > 2 { self.samples.removeFirst() }
            }
        }
    }
    func stop() {
        manager.stopDeviceMotionUpdates()
        lock.withLock { gravityZ = nil; samples = []; orientedAt = 0 }
    }
    /// Latest readings, or nil fields when the sensor is absent or stale (> 1 s old).
    func reading() -> Reading {
        let t = ProcessInfo.processInfo.systemUptime
        return lock.withLock {
            let pitch = gravityZ.flatMap { t - orientedAt <= 1 ? (DeviceTilt.cameraElevation(gravityZ: $0) * 10).rounded() / 10 : nil }
            return Reading(pitch: pitch, moving: DeviceTilt.moving(magnitudes: samples.filter { t - $0.t <= 2 }.map(\.g)))
        }
    }
}
