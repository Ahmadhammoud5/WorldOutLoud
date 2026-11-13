@preconcurrency import AVFoundation

@MainActor
protocol CameraAccess {
    var authorization: AVAuthorizationStatus { get }
    func requestPermission() async -> Bool
}

@MainActor
struct SystemCameraAccess: CameraAccess {
    var authorization: AVAuthorizationStatus { AVCaptureDevice.authorizationStatus(for: .video) }
    func requestPermission() async -> Bool {
        await AVCaptureDevice.requestAccess(for: .video)
    }
}
