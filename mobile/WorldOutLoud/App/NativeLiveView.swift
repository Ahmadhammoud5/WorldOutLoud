import SwiftUI
import AVFoundation

/// Screens of the app shell (web LocalWorkspace views).
enum LiveTab: String, Hashable, CaseIterable { case home, voice, memory, help, settings }

/// Native app shell (web LocalWorkspace): Home, Voice, Memory, Help and Settings with one Live session that keeps
/// running while you move between screens. The header shows the Live state and Stop Live on every screen.
struct LiveAppShell: View {
    @EnvironmentObject private var live: NativeLiveModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var tab: LiveTab = .home
    var body: some View {
        let t = live.text
        TabView(selection: $tab) {
            screen(LiveHomeView(tab: $tab), title: t.navHome).tabItem { Label(t.navHome, systemImage: "house.fill") }.tag(LiveTab.home)
            screen(LiveVoiceView(tab: $tab), title: t.navVoice).tabItem { Label(t.navVoice, systemImage: "mic.fill") }.tag(LiveTab.voice)
            screen(LiveMemoryView(), title: t.navMemory).tabItem { Label(t.navMemory, systemImage: "brain.head.profile") }.tag(LiveTab.memory)
            screen(LiveHelpView(), title: t.navHelp).tabItem { Label(t.navHelp, systemImage: "questionmark.circle") }.tag(LiveTab.help)
            screen(LiveSettingsView(), title: t.navSettings).tabItem { Label(t.navSettings, systemImage: "gearshape") }.tag(LiveTab.settings)
        }
        .tint(PremiumTheme.accent)
        .background(LiveKeyboardShortcuts())
        .environment(\.layoutDirection, live.prefs.language.isRTL ? .rightToLeft : .leftToRight)
        .environment(\.locale, live.prefs.language.locale)
        .preferredColorScheme(live.prefs.colorScheme)
        .modifier(MinimumTypeSize(size: live.prefs.minimumTypeSize))
        .onChange(of: scenePhase) { _, phase in
            // A locked screen or another app cannot keep the camera: stop and delete (web stoppedHidden).
            // Permission dialogs make the app inactive briefly while starting; Live itself stops when inactive.
            if phase == .background || (phase == .inactive && live.isLive) { live.stopForBackground() }
        }
        .onChange(of: tab) { _, value in live.memoryVisible = value == .memory }
        .sensoryFeedback(.success, trigger: live.isPaired)
    }
    private func screen<Content: View>(_ content: Content, title: String) -> some View {
        NavigationStack {
            VStack(spacing: 0) {
                // The scroll view starts just below the opaque navigation bar, so scrolled content is clipped there
                // instead of lying hidden behind it. It still runs under the floating tab bar, as the system intends.
                Rectangle().fill(PremiumTheme.background).frame(height: 1).accessibilityHidden(true)
                content
            }
            .background(PremiumTheme.background)
                .navigationTitle(title).navigationBarTitleDisplayMode(.inline)
                .toolbar { LiveHeader() }
                .toolbarBackground(PremiumTheme.background, for: .navigationBar).toolbarBackground(.visible, for: .navigationBar)
        }
    }
}

private struct MinimumTypeSize: ViewModifier {
    let size: DynamicTypeSize?
    @Environment(\.dynamicTypeSize) private var current
    func body(content: Content) -> some View {
        if let size, current < size { content.dynamicTypeSize(size) } else { content }
    }
}

/// Header status pill and Stop Live (web wl-header).
struct LiveHeader: ToolbarContent {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some ToolbarContent {
        ToolbarItem(placement: .topBarLeading) {
            Label { Text(pill) } icon: { Image(systemName: "circle.fill").font(.caption2) }
                .font(.footnote.weight(.semibold)).labelStyle(.titleAndIcon).lineLimit(1).fixedSize()
                .padding(.horizontal, 6).foregroundStyle(tone).accessibilityLabel(Text(pill)).accessibilityIdentifier("live.pill")
        }
        if live.isLive || live.busy || live.cleanupPending {
            ToolbarItem(placement: .topBarTrailing) {
                Button(role: .destructive) { live.stopLive() } label: { Label(live.text.stopLive, systemImage: "stop.fill").labelStyle(.titleAndIcon).fixedSize() }
                    .accessibilityHint("Stops the camera, microphone and speech, and deletes this session.")
                    .accessibilityIdentifier("native.stop")
            }
        }
    }
    private var pill: String {
        let t = live.text
        if live.switchingLanguage != nil { return t.languageSwitching }
        if live.cleanupPending && !live.isLive { return t.pillStopping }
        if live.busy && !live.isLive { return t.pillStarting }
        if !live.isPaired && !live.isLive { return t.pillPairing }
        if !live.isLive { return t.pillReady }
        if live.connectionLost { return t.pillOffline }
        if live.banner != nil { return t.pillWarning }
        return live.phase.copy(live.language).title
    }
    private var tone: Color { live.isLive ? (live.connectionLost || live.banner != nil ? PremiumTheme.error : PremiumTheme.accent) : PremiumTheme.secondaryText }
}

/// Hardware keyboard shortcuts (web Alt+A/S/R/M): Option-A ask/send, Option-S stop speaking, Option-R repeat, Option-M microphone.
private struct LiveKeyboardShortcuts: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        ZStack {
            Button("Ask") { live.tapToAsk() }.keyboardShortcut("a", modifiers: .option)
            Button("Stop speaking") { live.stopSpeaking() }.keyboardShortcut("s", modifiers: .option)
            Button("Repeat") { live.replay() }.keyboardShortcut("r", modifiers: .option)
            Button("Microphone") { live.toggleMicrophone() }.keyboardShortcut("m", modifiers: .option)
        }
        .opacity(0).frame(width: 0, height: 0).accessibilityHidden(true)
    }
}

// MARK: - Home

struct LiveHomeView: View {
    @EnvironmentObject private var live: NativeLiveModel
    @Binding var tab: LiveTab
    @AccessibilityFocusState private var statusFocused: Bool
    var body: some View {
        let t = live.text
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    #if DEBUG && targetEnvironment(simulator)
                    if ProcessInfo.processInfo.arguments.contains("--native-live-test") { Text("Simulator fixtures — no real camera, network or AI").font(.footnote) }
                    #endif
                    VStack(alignment: .leading, spacing: 6) {
                        Text(t.greeting).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader).id("native.top")
                        Text(live.isLive ? t.greetingLive : t.greetingSub).font(.title3).foregroundStyle(PremiumTheme.secondaryText)
                    }
                    LiveSessionStatus().accessibilityFocused($statusFocused)
                    if live.isLive {
                        LiveHero()
                        LiveAlertCard()
                        LiveCameraCard()
                        LiveStatusList()
                    } else {
                        LiveStartCard()
                        LiveLanguagePicker()
                    }
                    LiveQuickActions(tab: $tab)
                    if live.cleanupPending {
                        PremiumNotice(text: t.cleanupPending, symbol: "exclamationmark.triangle")
                        Button(t.retryCleanup) { Task { await live.cleanup() } }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                    }
                    Label(t.safety, systemImage: "shield").font(.body).foregroundStyle(PremiumTheme.secondaryText)
                        .fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("native.safety")
                }
                .frame(maxWidth: 680).padding(20).frame(maxWidth: .infinity)
            }
            .premiumScreen()
            .onChange(of: live.state) { _, state in
                if [.ready,.paired,.live,.expired,.error,.stopped].contains(state) { reader.scrollTo("native.top", anchor: .top);statusFocused = true }
            }
        }
    }
}

/// Session state and the latest status message (announced; web sessionStatus/error lines).
struct LiveSessionStatus: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(live.state.rawValue).font(.headline).accessibilityIdentifier("native.state")
            Text(live.message).accessibilityIdentifier("native.message").accessibilityAddTraits(.updatesFrequently)
                .fixedSize(horizontal: false, vertical: true)
            if !live.announcement.isEmpty {
                Text(live.announcement).font(.footnote).foregroundStyle(PremiumTheme.secondaryText).accessibilityIdentifier("native.announcement")
            }
        }
    }
}

/// Not live: pairing (address + six-digit code) or consent + Start Camera (web start card and pairing form).
struct LiveStartCard: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        VStack(alignment: .leading, spacing: 18) {
            HStack {
                LiveOrb(phase: .idle, size: 84)
                Spacer()
                Label(t.badge, systemImage: "sparkles").font(.subheadline.weight(.semibold)).padding(10)
                    .background(PremiumTheme.navy, in: Capsule()).accessibilityHidden(true)
            }
            Text(t.heroTitle).font(.largeTitle.bold()).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader)
            Text(t.heroText).fixedSize(horizontal: false, vertical: true)
        }
        .foregroundStyle(.white).padding(24).frame(maxWidth: .infinity, alignment: .leading)
        .background(PremiumTheme.hero, in: RoundedRectangle(cornerRadius: 30))
        if !live.isPaired { LivePairingCard() }
        else {
            PremiumCard {
                Toggle(isOn: $live.consent) { Text(t.consent).fixedSize(horizontal: false, vertical: true) }
                    .disabled(live.busy).accessibilityIdentifier("native.consent")
                LiveMicrophoneSwitch()
                Text(live.micEnabled ? "With the microphone on, just speak: questions are detected, sent and answered automatically. Microphone permission is requested only for voice."
                     : "The microphone is off: Live streams the camera only and does not request microphone permission.")
                    .font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
                Button { live.start() } label: { Label(live.busy ? t.starting : t.startCamera, systemImage: "camera.fill") }
                    .buttonStyle(AccessibleActionStyle())
                    .disabled(!live.consent || live.busy || live.cleanupPending)
                    .accessibilityHint(t.startHint)
                    .accessibilityIdentifier("native.start")
                Text(t.startHint).font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
                if live.busy { ProgressView(t.starting) }
                Button(t.disconnect, role: .destructive) { live.stop(disconnect: true) }
                    .buttonStyle(AccessibleActionStyle(emphasis: .secondary)).accessibilityIdentifier("native.disconnect")
            }
        }
    }
}

struct LivePairingCard: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        PremiumCard {
            Text(t.connectTitle).font(.title2.bold()).accessibilityAddTraits(.isHeader)
            Text(t.connectText).fixedSize(horizontal: false, vertical: true)
            TextField(t.addressLabel, text: $live.address)
                .textContentType(.URL).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                .textFieldStyle(.roundedBorder).accessibilityLabel(t.addressLabel).accessibilityIdentifier("native.address")
                .environment(\.layoutDirection, .leftToRight).disabled(live.busy)
            Button(t.testConnection) { live.check() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                .disabled(live.busy).accessibilityIdentifier("native.check")
            Text(t.pairTitle).font(.title3.bold()).accessibilityAddTraits(.isHeader)
            Text(t.pairText).fixedSize(horizontal: false, vertical: true)
            SecureField(t.pairCode, text: $live.code)
                .keyboardType(.numberPad).textContentType(.oneTimeCode).textFieldStyle(.roundedBorder)
                .accessibilityLabel(t.pairCode).accessibilityIdentifier("native.code")
                .environment(\.layoutDirection, .leftToRight)
                .onChange(of: live.code) { _, value in
                    let sanitized = String(value.filter { $0.isASCII && $0.isNumber }.prefix(6))
                    if sanitized != value { live.code = sanitized }
                }
            Button(live.state == .pairing ? t.pairing : t.pairButton) { live.pair() }
                .buttonStyle(AccessibleActionStyle())
                .disabled(live.busy || !NativeAPI.validCode(live.code))
                .accessibilityHint("Uses the single-use code displayed on your computer. No camera or audio is sent.")
                .accessibilityIdentifier("native.pair")
            if live.busy { ProgressView(live.state.rawValue) }
            Text(t.pairRules).font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
        }
    }
}

struct LiveLanguagePicker: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        PremiumCard {
            LiveChoices(title: live.text.languageLabel, options: UILanguage.allCases.map { ($0, $0.name) },
                        selection: live.switchingLanguage ?? live.prefs.language, id: "live.language") { live.selectLanguage($0) }
                .disabled(live.switchingLanguage != nil || live.busy)
        }
    }
}

struct LiveQuickActions: View {
    @EnvironmentObject private var live: NativeLiveModel
    @Environment(\.dynamicTypeSize) private var typeSize
    @Binding var tab: LiveTab
    var body: some View {
        let t = live.text
        VStack(alignment: .leading, spacing: 14) {
            Text(t.quick).font(PremiumTheme.TypeStyle.heading).accessibilityAddTraits(.isHeader)
            let items: [(LiveTab, String, String, String)] = [(.voice, t.qaVoice, t.qaVoiceText, "mic.fill"), (.memory, t.qaMemory, t.qaMemoryText, "brain.head.profile"),
                                                             (.help, t.qaHelp, t.qaHelpText, "questionmark.circle"), (.settings, t.qaSettings, t.qaSettingsText, "gearshape")]
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 14), count: typeSize.isAccessibilitySize ? 1 : 2), spacing: 14) {
                ForEach(items, id: \.0) { item in
                    Button { tab = item.0 } label: { OceanQuickActionLabel(title: item.1, detail: item.2, symbol: item.3) }
                        .buttonStyle(.plain).accessibilityIdentifier("live.quick.\(item.0.rawValue)")
                }
            }
        }
    }
}

struct LiveOrb: View {
    @EnvironmentObject private var live: NativeLiveModel
    var phase: OceanAssistantOrb.Phase
    var size: CGFloat
    var body: some View {
        if live.prefs.reduceMotion {
            Image(systemName: "eye.circle.fill").font(.system(size: size * 0.7)).foregroundStyle(PremiumTheme.teal).frame(width: size, height: size).accessibilityHidden(true)
        } else { OceanAssistantOrb(phase: phase, size: size) }
    }
}

// MARK: - Live parts (web LiveAssistant portals: hero, alert, status, conversation, camera)

/// Phase, errors and the main actions while Live is on.
struct LiveHero: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let phase = live.phase
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                LiveOrb(phase: orb(phase), size: 72)
                Spacer()
                Label { Text("\(live.text.badge) · LIVE") } icon: { Image(systemName: "sparkles") }
                    .font(.subheadline.weight(.semibold)).padding(10).background(PremiumTheme.navy, in: Capsule()).accessibilityHidden(true)
            }
            LivePhaseBlock()
            LiveMessages()
            LiveActions()
        }
        .foregroundStyle(.white).padding(22).frame(maxWidth: .infinity, alignment: .leading)
        .background(PremiumTheme.hero, in: RoundedRectangle(cornerRadius: 28))
    }
    private func orb(_ phase: LivePhase) -> OceanAssistantOrb.Phase {
        switch phase {
        case .speaking, .notice, .preparing, .warning: .speaking
        case .thinking: .processing
        case .listening, .hearing, .manual, .recording: .listening
        default: .idle
        }
    }
}

struct LivePhaseBlock: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let copy = live.phase.copy(live.language)
        VStack(alignment: .leading, spacing: 4) {
            Text(copy.title).font(.title2.bold())
            Text(copy.hint).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("live.phase")
        .onChange(of: live.phase) { _, phase in
            // Spoken by VoiceOver only when the app's own voice is off (otherwise sounds and speech already say it).
            guard UIAccessibility.isVoiceOverRunning, !live.prefs.voiceAnswers else { return }
            AccessibilityNotification.Announcement(phase.copy(live.language).title).post()
        }
    }
}

/// Error, notices and the historical-evidence note (web errorBlock, notice and notes).
struct LiveMessages: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        VStack(alignment: .leading, spacing: 8) {
            if let error = live.lastError, live.isLive { Text(error).font(.callout.weight(.semibold)).accessibilityIdentifier("live.error") }
            if let notice = live.notice { Text(notice).font(.callout) }
            if live.historicalFrame != nil { Text(t.historicalNext).font(.callout) }
            if live.runtime?.power?.on_battery == true { Text(t.battery).font(.callout) }
            if let fault = live.micFault { Text(fault).font(.callout) }
        }
    }
}

/// Microphone switch, Ask / Send question, Speak again / Stop speaking and recovery (web hero actions).
struct LiveActions: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        VStack(spacing: 12) {
            LiveMicrophoneSwitch()
            Button { live.tapToAsk() } label: { Label(live.manualCapture || live.phase == .recording ? t.send : t.ask, systemImage: "mic.fill") }
                .buttonStyle(AccessibleActionStyle())
                .disabled(!live.isLive || live.processing || live.switchingLanguage != nil || !live.micEnabled || live.micPermission != .granted)
                .accessibilityHint("Option-A. In hands-free mode you can just talk instead.")
                .accessibilityIdentifier("native.ask")
            if live.speakingKind == .answer {
                Button { live.stopSpeaking() } label: { Label(t.stopSpeaking, systemImage: "stop.fill") }
                    .buttonStyle(AccessibleActionStyle(emphasis: .secondary)).accessibilityHint("Option-S").accessibilityIdentifier("native.stopSpeaking")
            } else {
                Button { live.replay() } label: { Label(t.speakAgain, systemImage: "arrow.clockwise") }
                    .buttonStyle(AccessibleActionStyle(emphasis: .secondary)).disabled(live.answer == nil || live.processing)
                    .accessibilityHint("Option-R").accessibilityIdentifier("native.replay")
            }
            if live.micFault != nil && live.micEnabled {
                Button(t.retryMic) { live.retryMicrophone() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
            }
        }
    }
}

/// Prominent microphone ON/OFF with its live status (icon and text, never colour alone).
struct LiveMicrophoneSwitch: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let status = live.micStatus, t = live.text
        VStack(alignment: .leading, spacing: 10) {
            Toggle(isOn: Binding(get: { live.micEnabled }, set: { live.setMicrophone($0) })) {
                Label(live.micEnabled ? t.micOn : t.micOff, systemImage: live.micEnabled ? "mic.fill" : "mic.slash.fill").frame(maxWidth: .infinity)
            }
            .toggleStyle(.button).buttonStyle(AccessibleActionStyle(emphasis: .secondary))
            .accessibilityLabel(t.statusMicrophone).accessibilityValue(live.micEnabled ? t.micOn : t.micOff)
            .accessibilityHint("Option-M. Turning it off stops audio capture at once. The camera keeps streaming.")
            .accessibilityIdentifier("native.micToggle")
            Label(status.title, systemImage: status.symbol).font(.headline)
                .accessibilityElement(children: .ignore).accessibilityLabel(status.title)
                .accessibilityIdentifier("native.micStatus").accessibilityAddTraits(.updatesFrequently)
            if status == .denied {
                Button("Open iPhone Settings") { if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) } }
                    .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
            }
        }
        .onChange(of: status) { _, value in
            guard UIAccessibility.isVoiceOverRunning, [.off, .listening, .processing, .denied, .unavailable].contains(value) else { return }
            AccessibilityNotification.Announcement(value.title).post()
        }
    }
}

/// Latest warning (web alert card): shown for 8 seconds; read by VoiceOver only when warnings are not spoken.
struct LiveAlertCard: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        PremiumCard {
            Label(t.alertTitle, systemImage: live.banner == nil ? "checkmark.shield" : "exclamationmark.triangle.fill")
                .font(.headline).accessibilityAddTraits(.isHeader)
            if let banner = live.banner {
                Text(banner.text).font(.title3.bold()).foregroundStyle(PremiumTheme.error)
                    .environment(\.layoutDirection, banner.language == "ar" ? .rightToLeft : .leftToRight)
                    .accessibilityIdentifier("live.warning")
            } else { Text(t.noAlert).foregroundStyle(PremiumTheme.secondaryText) }
        }
    }
}

/// Camera, Microphone, Obstacles and Face privacy rows (web wl-status) plus limited-awareness notes.
struct LiveStatusList: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        PremiumCard(spacing: 10) {
            row(t.statusCamera, live.camera.status == .running || live.isLive ? t.live : t.off, on: live.isLive)
            row(t.statusMicrophone, live.micStatus.title(t), on: [.listening, .hearing].contains(live.micStatus))
            row(t.statusAwareness, awarenessText, on: live.prefs.alertsOn && live.awareness != nil && live.limitedReason == nil)
            row(t.statusPrivacy, live.privacy == nil ? t.privacyWaiting : live.privacy?.status == "failed" ? t.privacyFailed : t.privacyOn, on: live.privacy?.status == "redacted")
            if let reason = live.limitedReason {
                Text("\(t.limitedTitle). \(limitedText(reason))").font(.callout.weight(.semibold)).foregroundStyle(PremiumTheme.error)
                if reason == "dark", (live.quality?.brightness ?? 99) < 3 { Text(t.blackImage).font(.callout) }
            }
            Text(t.awakeNote).font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
        }
        .accessibilityIdentifier("live.status")
    }
    private func limitedText(_ reason: String) -> String { reason == "offline" ? live.text.offlineLimited : live.text.limitedReasons[reason] ?? reason }
    private var awarenessText: String {
        let t = live.text
        if live.connectionLost { return "\(t.limited): \(t.offlineLimited)" }
        if !live.prefs.alertsOn { return t.alertsOff }
        guard live.isLive, let awareness = live.awareness else { return t.notWatching }
        if let reason = live.limitedReason { return "\(t.limited): \(limitedText(reason))" }
        if !live.facingForward { return t.directionNeeded }
        return awareness.obstacles.isEmpty ? t.watching : "\(awareness.obstacles.count) \(t.inView)"
    }
    private func row(_ label: String, _ value: String, on: Bool) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Image(systemName: on ? "circle.fill" : "circle").font(.caption).foregroundStyle(on ? PremiumTheme.accent : PremiumTheme.secondaryText).accessibilityHidden(true)
            Text(label)
            Spacer(minLength: 8)
            Text(value).bold().multilineTextAlignment(.trailing)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Supervisor camera card: the smooth on-device masked preview, else the server-redacted sample; never raw video.
struct LiveCameraCard: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        PremiumCard(spacing: 12) {
            HStack {
                Text(t.cameraView).font(.headline).accessibilityAddTraits(.isHeader)
                Spacer()
                Button(live.prefs.showCamera ? t.hide : t.show) { live.update { $0.showCamera.toggle() } }
                    .accessibilityValue(live.prefs.showCamera ? t.show : t.hide).accessibilityIdentifier("live.cameraToggle")
            }
            if live.prefs.showCamera {
                ZStack {
                    if let image = live.previewStats.state == "live" ? live.smoothPreview : nil {
                        Image(uiImage: image).resizable().scaledToFit()
                            .accessibilityLabel(t.previewNote).accessibilityIdentifier("native.smoothPreview")
                    } else if let image = live.preview, live.previewFresh {
                        Image(uiImage: image).resizable().scaledToFit()
                            .accessibilityLabel("Server privacy-processed camera sample. May be delayed.").accessibilityIdentifier("native.preview")
                    } else {
                        Text(live.isLive ? t.previewWaiting : "").frame(maxWidth: .infinity, minHeight: 160).foregroundStyle(PremiumTheme.secondaryText)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 160).background(Color.black.opacity(0.85), in: RoundedRectangle(cornerRadius: 18))
                .overlay(alignment: .topLeading) { overlayTop.padding(10) }
                .overlay(alignment: .bottomLeading) { overlayBottom.padding(10) }
                Text(t.previewNote).font(.footnote).foregroundStyle(PremiumTheme.secondaryText).fixedSize(horizontal: false, vertical: true)
            }
            Text(live.privacyStatus).font(.footnote).accessibilityIdentifier("native.privacy")
        }
    }
    private var overlayTop: some View {
        HStack(spacing: 8) {
            if live.isLive { chip("● LIVE") }
            if let start = live.startedAt, live.isLive {
                TimelineView(.periodic(from: start, by: 1)) { context in chip(Self.clock(context.date.timeIntervalSince(start))) }
                    .accessibilityLabel("Session time")
            }
        }
    }
    private var overlayBottom: some View {
        VStack(alignment: .leading, spacing: 6) {
            chip(perception)
            chip("\(live.previewStats.state == "live" ? "Preview \(live.previewStats.fps) fps" : "Preview: server frames") · AI \(String(format: "%.1f", live.analysisRate))/s")
        }
    }
    private var perception: String {
        guard live.isLive else { return "Camera off" }
        if live.evidenceReady, let age = live.evidenceAge { return String(format: "Ready · %.1f s", age) }
        if let issue = live.quality?.issue { return LiveRules.issue[issue] ?? "Not usable" }
        return "Waiting for a clear view"
    }
    private func chip(_ text: String) -> some View {
        Text(text).font(.caption.weight(.semibold)).foregroundStyle(.white).padding(.horizontal, 8).padding(.vertical, 4)
            .background(.black.opacity(0.6), in: Capsule())
    }
    static func clock(_ seconds: Double) -> String {
        let s = max(0, Int(seconds)), h = s / 3600, m = (s / 60) % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, s % 60) : String(format: "%d:%02d", m, s % 60)
    }
}

// MARK: - Voice

struct LiveVoiceView: View {
    @EnvironmentObject private var live: NativeLiveModel
    @Binding var tab: LiveTab
    var body: some View {
        let t = live.text
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text(t.voiceTitle).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                Text("\(t.speakingIn): \(live.prefs.language.name)\(live.prefs.autoDetect ? " (\(t.autoDetected))" : "")")
                    .font(.title3)
                if live.isLive {
                    LiveAlertCard()
                    LiveConversation()
                    LiveCameraCard()
                    LiveStatusList()
                } else {
                    PremiumCard {
                        LiveOrb(phase: .idle, size: 72)
                        Text(t.voiceIdle).fixedSize(horizontal: false, vertical: true)
                        Button { if live.consent && live.isPaired { live.start() } else { tab = .home } } label: { Label(t.startCamera, systemImage: "camera.fill") }
                            .buttonStyle(AccessibleActionStyle()).disabled(live.busy || live.cleanupPending)
                            .accessibilityIdentifier("live.voiceStart")
                    }
                }
            }
            .frame(maxWidth: 680).padding(20).frame(maxWidth: .infinity)
        }
        .premiumScreen()
    }
}

/// Transcript of the last six turns, answer provenance, the exact evidence frame and memory citation (web conversation).
struct LiveConversation: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let t = live.text
        PremiumCard {
            LivePhaseBlock()
            if live.historicalFrame != nil {
                PremiumNotice(text: t.historicalNote, symbol: "clock.arrow.circlepath")
                Button(t.useCurrent) { live.useCurrentView() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
            }
            LiveMessages()
            Text(t.conversation).font(.headline).accessibilityAddTraits(.isHeader)
            if live.turns.isEmpty { Text(t.emptyConversation).foregroundStyle(PremiumTheme.secondaryText) }
            ForEach(live.turns) { turn in
                VStack(alignment: .leading, spacing: 6) {
                    (Text("\(t.you): ").bold() + Text(turn.answer.question)).accessibilityIdentifier("native.question")
                    (Text("\(t.assistant): ").bold() + Text(turn.answer.answer)).textSelection(.enabled).accessibilityIdentifier("native.answer")
                }
                .environment(\.layoutDirection, turn.answer.language == "ar" ? .rightToLeft : .leftToRight)
                .accessibilityElement(children: .combine)
            }
            if let answer = live.answer { LiveAnswerDetails(answer: answer) }
            LiveActions()
            Text(t.shortcuts).font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
            Text(t.safetyShort).font(.footnote).fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct LiveAnswerDetails: View {
    @EnvironmentObject private var live: NativeLiveModel
    let answer: NativeAnswer
    var body: some View {
        let t = live.text
        VStack(alignment: .leading, spacing: 8) {
            Text(meta).font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
            if let preview = answer.evidence_preview.flatMap(NativePreview.image(base64:)) {
                Image(uiImage: preview).resizable().scaledToFit().frame(maxHeight: 220)
                    .accessibilityLabel("Exact camera frame this answer was based on (faces covered)")
                Text(provenance).font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
            }
            if let memory = answer.memory {
                Text("\(t.memoryFrom): “\(memory.text)” · \(time(memory.seen_at)) · OCR \(Int(((memory.confidence ?? 0) * 100).rounded()))%\(memory.door == "text_on_door" ? " · on a detected door" : "")\((memory.alternatives ?? []).isEmpty ? "" : " · \(t.memoryOthers): " + (memory.alternatives ?? []).map { "“\($0.text)” \(time($0.seen_at))" }.joined(separator: ", "))")
                    .font(.footnote)
            }
            if let note = answer.speech_model_note {
                Text("\(Self.speechNotes[note] ?? "The Arabic speech model was not used"); \(Self.model(answer.speech_model ?? "")) transcribed this question, so recognition may be less accurate.")
                    .font(.footnote)
            }
        }
    }
    static let speechNotes = ["arabic_model_skipped_low_memory": "Not enough free memory to load the Arabic speech model",
                              "arabic_model_load_failed": "The Arabic speech model could not be loaded",
                              "arabic_model_missing": "The Arabic speech model is not provisioned on this computer"]
    static func model(_ name: String) -> String { ["faster-whisper-base": "Whisper Base", "faster-whisper-small": "Whisper Small"][name] ?? name }
    private func time(_ iso: String?) -> String { iso.flatMap(NativeAPI.date).map { $0.formatted(date: .omitted, time: .standard) } ?? "" }
    private var meta: String {
        var parts: [String] = []
        if answer.evidence_mode == "historical" { parts.append("Stored frame \(answer.frame_id.map(String.init) ?? "?") from \(time(answer.sampled_at)) (historical)") }
        else {
            var s = "Live camera view"
            if let age = answer.evidence_age_seconds { s += String(format: ", %.1f s old", age) }
            if let id = answer.frame_id { s += " · saved as frame \(id)" }
            parts.append(s)
        }
        let timings: [(String, Double?)] = [("Speech", answer.transcription_seconds), ("View", answer.retrieval_seconds), ("Answer", answer.answering_seconds), ("Total", answer.total_seconds)]
        parts += timings.compactMap { name, value in value.map { String(format: "\(name) %.1f s", $0) } }
        if let model = answer.speech_model { parts.append("Heard by \(Self.model(model))") }
        return parts.joined(separator: " · ")
    }
    private var provenance: String {
        let source = answer.evidence_source == "live" ? "live frame #\(answer.frame_sequence.map(String.init) ?? "?")" : answer.frame_id.map { "stored frame \($0)" } ?? "a snapshot"
        let age = answer.evidence_age_seconds.map { String(format: " (%.1f s old when chosen)", $0) } ?? ""
        return "Answered from \(source)\(answer.sampled_at.map { ", captured \(time($0))" } ?? "")\(age)"
    }
}
