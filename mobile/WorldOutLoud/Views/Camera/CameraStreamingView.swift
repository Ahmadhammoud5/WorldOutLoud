import SwiftUI

struct CameraStreamingView: View {
  @ObservedObject var model: CameraStreamingModel
  @ObservedObject var camera: CameraManager
  @Environment(\.dismiss) private var dismiss
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize
  private var preview: some View {
    ZStack {
      // CameraScreen hands off this same session; no capture owner,
      // input, output or session lifecycle is created by the sheet.
      CameraPreview(session: camera.session)
        .accessibilityHidden(camera.status != .running)
      if camera.status != .running {
        PremiumTheme.secondarySurface
        Image(systemName: "camera.fill").font(.largeTitle).accessibilityHidden(true)
          .accessibilityIdentifier("streaming.previewUnavailable")
      }
    }
    .clipShape(RoundedRectangle(cornerRadius: PremiumTheme.Radius.card))
    .overlay(
      RoundedRectangle(cornerRadius: PremiumTheme.Radius.card).strokeBorder(
        PremiumTheme.border, lineWidth: 1)
    )
    .accessibilityElement(children: .contain)
    .accessibilityLabel(
      camera.status == .running ? "Local iPhone camera preview" : camera.statusTitle
    )
    .accessibilityIdentifier("streaming.preview")
  }
  var body: some View {
    VStack(spacing: 0) {
      GeometryReader { geometry in
        VStack(spacing: 0) {
          preview.frame(height: min(300, max(100, geometry.size.height * 0.34)))
            .padding(.horizontal, 24).padding(.top, 12)
          ScrollView {
            VStack(alignment: .leading, spacing: 24) {
              if dynamicTypeSize.isAccessibilitySize {
                Text("Camera Streaming").font(.title.bold()).accessibilityAddTraits(.isHeader)
              }
              if camera.status != .running {
                Text(camera.statusTitle).font(.headline)
                if camera.status == .denied {
                  Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                      UIApplication.shared.open(url)
                    }
                  }.accessibilityIdentifier("streaming.cameraSettings")
                }
                if [.unavailable, .failed, .interrupted].contains(camera.status) {
                  Button("Try Camera Again") { camera.retry() }
                    .accessibilityIdentifier("streaming.cameraRetry")
                }
              }
              PremiumCard {
                Text(model.statusText).font(.title2.bold()).foregroundStyle(PremiumTheme.accent)
                  .accessibilityIdentifier("streaming.status")
                if model.isDevelopmentMock {
                  Text("Development mock — no network streaming")
                    .font(.headline).accessibilityIdentifier("streaming.disclaimer")
                  if !model.cameraAvailable {
                    Text("Start an authorized local camera before starting this diagnostic.")
                  }
                } else {
                  Text(
                    "The repository has no verified streaming or frame-ingestion API. Start Streaming is disabled. Server Reachable checks HTTP liveness only."
                  )
                  .accessibilityIdentifier("streaming.unavailable")
                }
                Button("Start Streaming") { model.start() }
                  .disabled(!model.canStart).accessibilityIdentifier("streaming.start")
                  .accessibilityHint(
                    model.isDevelopmentMock
                      ? "Starts only the labeled development mock. No upload occurs."
                      : "Requires an agreed and implemented backend streaming contract.")
                Button("Stop Streaming") { model.stop() }.buttonStyle(
                  AccessibleActionStyle(emphasis: .secondary)
                )
                .disabled(!model.canStop).accessibilityIdentifier("streaming.stop")
              }
              if model.isDevelopmentMock {
                Text(
                  "Frames delivered to mock: \(model.delivered). Samples skipped: \(model.dropped)."
                )
                .monospacedDigit().accessibilityIdentifier("streaming.counts")
              }
              if model.state == .connecting || model.state == .stopping {
                ProgressView(model.state == .stopping ? "Stopping mock…" : "Connecting mock…")
                  .progressViewStyle(HealthProgressStyle())
              }
              if let error = model.errorMessage {
                Text(error).foregroundStyle(PremiumTheme.error).accessibilityIdentifier(
                  "streaming.error")
                if model.isDevelopmentMock {
                  Button("Retry Mock") { model.start() }.disabled(!model.canStart)
                    .accessibilityIdentifier("streaming.retry")
                }
              }
              PremiumCard {
                DisclosureGroup("Preview and privacy details") {
                  if camera.status != .running { Text(camera.statusMessage) }
                  if model.isDevelopmentMock {
                    Text(
                      model.usesSyntheticFrames
                        ? "Generated Simulator samples pass through the local camera JPEG pipeline. No physical camera is used."
                        : "Local camera samples go only to an in-memory mock. No frames reach a server."
                    )
                  }
                  Text(
                    "Local preview shows this iPhone’s camera. Local sampling keeps the newest JPEG in memory. The development mock does not establish a network connection, server receipt, storage or live video delivery."
                  )
                  Text(
                    "Start is always explicit. Leaving this diagnostic or the camera, inactivity, camera loss or server changes stops the mock. No automatic restart, frame persistence or frame-content logs."
                  )
                }
                .accessibilityIdentifier("streaming.details")
              }
            }
            .font(.body).foregroundStyle(PremiumTheme.text).buttonStyle(AccessibleActionStyle())
            .padding(24).frame(maxWidth: .infinity, alignment: .leading)
          }.accessibilityIdentifier("streaming.controls")
        }
      }
    }
    .background(PremiumTheme.background)
    .tint(PremiumTheme.accent)
    .modifier(
      PremiumNavigationChrome(
        title: "Camera Streaming", backIdentifier: "streaming.back",
        onBack: {
          model.stop()
          dismiss()
        })
    )
    .onDisappear { model.stop() }
  }
}
