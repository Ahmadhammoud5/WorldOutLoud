import SwiftUI

struct CameraStreamingView: View {
    @ObservedObject var model: CameraStreamingModel
    @ObservedObject var camera: CameraManager
    @Environment(\.dismiss) private var dismiss
    @State private var asking = false
    private var preview: some View {
        ZStack {
            // CameraScreen hands off this same session; no capture owner,
            // input, output or session lifecycle is created by the sheet.
            CameraPreview(session: camera.session)
                .accessibilityHidden(camera.status != .running)
            if camera.status != .running {
                Color(uiColor: .secondarySystemBackground)
                Image(systemName: "camera.fill").font(.largeTitle).accessibilityHidden(true)
                .accessibilityIdentifier("streaming.previewUnavailable")
            }
        }
        .clipped()
        .accessibilityElement(children: .contain)
        .accessibilityLabel(camera.status == .running ? "Local iPhone camera preview" : camera.statusTitle)
        .accessibilityIdentifier("streaming.preview")
    }
    var body: some View {
        GeometryReader { geometry in
            VStack(spacing: 0) {
                preview.frame(height: min(300, max(100, geometry.size.height * 0.34)))
                    .padding(.horizontal, 24).padding(.top, 12)
                ScrollView {
                    VStack(alignment: .leading, spacing: 24) {
                        if camera.status != .running {
                            Text(camera.statusTitle).font(.headline)
                            if camera.status == .denied {
                                Button("Open Settings") {
                                    if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                                }.accessibilityIdentifier("streaming.cameraSettings")
                            }
                            if [.unavailable, .failed, .interrupted].contains(camera.status) {
                                Button("Try Camera Again") { camera.retry() }
                                    .accessibilityIdentifier("streaming.cameraRetry")
                            }
                        }
                        Text(model.statusText).font(.headline).accessibilityIdentifier("streaming.status")
                        if model.isDevelopmentMock {
                            Text("Development mock — no network streaming")
                                .font(.headline).accessibilityIdentifier("streaming.disclaimer")
                            if !model.cameraAvailable { Text("Start an authorized local camera before starting this diagnostic.") }
                        } else if model.isNetworkTransport {
                            Text("Frames are sent over HTTPS to your consented session. Selected frames and questions expire after 15 minutes. Stop ends transmission; the operator can delete the session immediately.")
                        } else {
                            Text("There is no verified session configured on this phone. Join a consented demo session in Server Settings. Server Reachable checks HTTP liveness only.")
                                .accessibilityIdentifier("streaming.unavailable")
                        }
                        Button("Start Streaming") { model.start() }
                            .disabled(!model.canStart).accessibilityIdentifier("streaming.start")
                            .accessibilityHint(model.isNetworkTransport ? "Sends camera frames to your consented HTTPS session." : model.isDevelopmentMock ? "Starts only the labeled development mock. No upload occurs." : "Join a consented session in Server Settings first.")
                        Button("Stop Streaming") { model.stop() }
                            .disabled(!model.canStop).accessibilityIdentifier("streaming.stop")
                        if model.isNetworkTransport {
                            Button("Ask while streaming") { asking = true }
                                .disabled(model.state != .streaming)
                        }
                        if model.isDevelopmentMock || model.isNetworkTransport {
                            Text(model.isDevelopmentMock ? "Frames delivered to mock: \(model.delivered). Samples skipped: \(model.dropped)." : "Send attempts completed: \(model.delivered). Local samples skipped: \(model.dropped). Check the dashboard for stored frames.")
                                .monospacedDigit().accessibilityIdentifier("streaming.counts")
                        }
                        if model.state == .connecting || model.state == .stopping {
                            ProgressView(model.isDevelopmentMock ? (model.state == .stopping ? "Stopping mock…" : "Connecting mock…") : (model.state == .stopping ? "Stopping…" : "Connecting…"))
                                .progressViewStyle(HealthProgressStyle())
                        }
                        if let error = model.errorMessage {
                            Text(error).accessibilityIdentifier("streaming.error")
                            if model.isDevelopmentMock {
                                Button("Retry Mock") { model.start() }.disabled(!model.canStart)
                                    .accessibilityIdentifier("streaming.retry")
                            }
                        }
                        DisclosureGroup("Preview and privacy details") {
                            if camera.status != .running { Text(camera.statusMessage) }
                            if model.isDevelopmentMock {
                                Text(model.usesSyntheticFrames
                                     ? "Generated Simulator samples pass through the local camera JPEG pipeline. No physical camera is used."
                                     : "Local camera samples go only to an in-memory mock. No frames reach a server.")
                            }
                            Text(model.isNetworkTransport ? "Local preview shows this phone. Only the latest sampled JPEG is sent, with one upload in flight. Sampling time is client receipt time, not exposure time. Acknowledgments report processing; selection can reject a frame." : "Local preview shows this iPhone’s camera. The development mock does not establish a network connection.")
                            Text(model.isNetworkTransport ? "Start is explicit. Stop, leaving Streaming or Camera, inactivity, camera loss and server changes end transmission. No automatic reconnect. The server retains consented evidence until deletion or expiry." : "Start is always explicit. Leaving this diagnostic or the camera, inactivity, camera loss or server changes stops the mock. No automatic restart, frame persistence or frame-content logs.")
                        }
                        .accessibilityIdentifier("streaming.details")
                    }
                    .font(.body).foregroundStyle(.primary).buttonStyle(AccessibleActionStyle())
                    .padding(24).frame(maxWidth: .infinity, alignment: .leading)
                }.accessibilityIdentifier("streaming.controls")
            }
        }
        .background(Color(uiColor: .systemBackground))
        .toolbar(.hidden, for: .navigationBar)
        .safeAreaInset(edge: .top) {
            HStack(alignment: .top, spacing: 16) {
                Button("Back") { model.stop(); dismiss() }.font(.body).foregroundStyle(.primary)
                    .buttonStyle(.plain).frame(minWidth: 44, minHeight: 44)
                    .accessibilityIdentifier("streaming.back")
                Text("Camera Streaming").font(.headline).accessibilityAddTraits(.isHeader)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            }.padding(.horizontal, 24).background(Color(uiColor: .systemBackground))
        }
        .onDisappear { model.stop() }
        .sheet(isPresented: $asking) {
            NavigationStack { VoiceRecordingView(snapshotProvider: { camera.latestFrame }) }
        }
    }
}
