import SwiftUI
import AVFoundation

// MARK: - Memory (web MemoryView): actual evidence of this session only, never sample data

struct LiveMemoryView: View {
    @EnvironmentObject private var live: NativeLiveModel
    @State private var search = ""
    @State private var selected: NativeStoredFrame?
    @State private var image: UIImage?
    @State private var imageError: String?
    var body: some View {
        let t = live.text
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text(t.memoryTitle).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                Text(t.memoryIntro).fixedSize(horizontal: false, vertical: true)
                if !live.isLive { PremiumNotice(text: t.memoryIdle, symbol: "lock.shield") }
                else { content }
            }
            .frame(maxWidth: 680).padding(20).frame(maxWidth: .infinity)
        }
        .premiumScreen()
        .onAppear { live.memoryVisible = true }
        .onDisappear { live.memoryVisible = false }
        .onChange(of: live.isLive) { _, on in if !on { selected = nil;image = nil } }
        .task(id: selected?.id) {
            image = nil;imageError = nil
            guard let id = selected?.id else { return }
            image = await live.frameImage(id)
            if image == nil { imageError = "Image unavailable" }
        }
        .refreshable { await live.refreshMemory() }
    }
    @ViewBuilder private var content: some View {
        let t = live.text, query = search.trimmingCharacters(in: .whitespaces).lowercased()
        let signs = live.events.filter { query.isEmpty || $0.text.lowercased().contains(query) }
        let views = live.frames.filter { f in query.isEmpty || "\(f.ocr_text ?? "") \(f.objects.map(\.label).joined(separator: " "))".lowercased().contains(query) }
        if live.historicalFrame != nil {
            PremiumNotice(text: t.historicalNote, symbol: "clock.arrow.circlepath")
            Button(t.useCurrent) { live.useCurrentView() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
        }
        TextField(t.search, text: $search).textFieldStyle(.roundedBorder).accessibilityIdentifier("memory.search")
        if let status = live.memoryStatus { Text(status).font(.footnote).foregroundStyle(PremiumTheme.error) }
        Button(t.refresh) { Task { await live.refreshMemory() } }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
        PremiumCard(spacing: 10) {
            Text("\(t.signs) (\(signs.count))").font(.title3.bold()).accessibilityAddTraits(.isHeader)
            if signs.isEmpty { Text(t.noSigns).foregroundStyle(PremiumTheme.secondaryText) }
            ForEach(signs) { sign in
                VStack(alignment: .leading, spacing: 4) {
                    Text(sign.text).font(.headline).environment(\.layoutDirection, sign.language == "ar" ? .rightToLeft : .leftToRight)
                    Text("\(time(sign.last_seen))\(sign.door == "text_on_door" ? " · \(t.onDoor)" : sign.door == "door_in_view" ? " · \(t.nearDoor)" : "") · OCR \(Int(((sign.confidence ?? 0) * 100).rounded()))%")
                        .font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
                    if let frameID = sign.frame_id, let frame = live.frames.first(where: { $0.id == frameID }) {
                        Button(t.viewImage) { selected = frame }.accessibilityLabel("\(t.viewImage): \(sign.text)")
                    }
                }
                .padding(.vertical, 4)
            }
        }
        PremiumCard(spacing: 10) {
            Text("\(t.framesTitle) (\(views.count))").font(.title3.bold()).accessibilityAddTraits(.isHeader)
            if views.isEmpty { Text(t.noFrames).foregroundStyle(PremiumTheme.secondaryText) }
            ForEach(views) { frame in
                Button { selected = frame } label: {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(time(frame.sampled_at)).bold()
                        Text("\(frame.objects.map(\.label).joined(separator: ", ").isEmpty ? "—" : frame.objects.map(\.label).joined(separator: ", "))\((frame.ocr_text ?? "").isEmpty ? "" : " · “\(frame.ocr_text!)”")")
                            .font(.footnote).multilineTextAlignment(.leading)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                }
                .accessibilityAddTraits(selected?.id == frame.id ? .isSelected : [])
            }
        }
        if let selected {
            PremiumCard(spacing: 12) {
                Text("\(t.framesTitle): \(time(selected.sampled_at))").font(.title3.bold()).accessibilityAddTraits(.isHeader)
                if let image { LiveStoredFrameImage(frame: selected, image: image) }
                else if let imageError { Text(imageError).foregroundStyle(PremiumTheme.error) }
                else { ProgressView() }
                Text("\(selected.objects.map { "\($0.label) \(Int((($0.confidence ?? 0) * 100).rounded()))%" }.joined(separator: ", ").isEmpty ? "—" : selected.objects.map { "\($0.label) \(Int((($0.confidence ?? 0) * 100).rounded()))%" }.joined(separator: ", "))\((selected.ocr_text ?? "").isEmpty ? "" : " · “\(selected.ocr_text!)”")")
                    .font(.footnote)
                Button { live.askAbout(frame: selected.id) } label: { Label(t.askAbout, systemImage: "mic.fill") }
                    .buttonStyle(AccessibleActionStyle()).disabled(image == nil).accessibilityIdentifier("memory.askAbout")
                DisclosureGroup("Stored evidence and coordinates") {
                    Text(evidence(selected)).font(.caption.monospaced()).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
        PremiumCard(spacing: 10) {
            Text("\(t.questions) (\(live.questions.count))").font(.title3.bold()).accessibilityAddTraits(.isHeader)
            if live.questions.isEmpty { Text(t.noQuestions).foregroundStyle(PremiumTheme.secondaryText) }
            ForEach(live.questions) { q in
                VStack(alignment: .leading, spacing: 4) {
                    Text(q.response?.question ?? "").bold()
                    Text(q.response?.answer ?? "")
                    Text("\(time(q.received_at)) · \(q.evidence_mode == "historical" ? t.savedView : t.liveView)").font(.footnote).foregroundStyle(PremiumTheme.secondaryText)
                }
                .environment(\.layoutDirection, q.response?.language == "ar" ? .rightToLeft : .leftToRight)
                .accessibilityElement(children: .combine)
            }
        }
    }
    private func time(_ iso: String?) -> String { iso.flatMap(NativeAPI.date).map { $0.formatted(date: .omitted, time: .standard) } ?? "—" }
    private func evidence(_ frame: NativeStoredFrame) -> String {
        let objects = frame.objects.map { o in "\(o.label) \(String(format: "%.2f", o.confidence ?? 0)) [\([o.x1, o.y1, o.x2, o.y2].map { $0.map { String(format: "%.0f", $0) } ?? "?" }.joined(separator: ","))]" }
        let lines = (frame.ocr_evidence?.lines ?? []).compactMap { $0.coordinates?.map { "(\($0.map { String(format: "%.0f", $0) }.joined(separator: ",")))" }.joined(separator: " ") }
        return "objects: \(objects.joined(separator: "; "))\nocr (\(frame.ocr_evidence?.language ?? "—")): \(frame.ocr_evidence?.text ?? frame.ocr_text ?? "")\nlines: \(lines.joined(separator: "; "))\nprepared pixels: \(Int(frame.width ?? 0)) × \(Int(frame.height ?? 0)) · detector \(frame.detector ?? "—")"
    }
}

/// Stored, server-redacted view with detector boxes and OCR polygons drawn over it (positions only).
struct LiveStoredFrameImage: View {
    let frame: NativeStoredFrame
    let image: UIImage
    var body: some View {
        Image(uiImage: image).resizable().scaledToFit()
            .overlay {
                GeometryReader { geometry in
                    let sx = geometry.size.width / max(1, frame.width ?? image.size.width), sy = geometry.size.height / max(1, frame.height ?? image.size.height)
                    Canvas { context, _ in
                        for object in frame.objects {
                            guard let x1 = object.x1, let y1 = object.y1, let x2 = object.x2, let y2 = object.y2 else { continue }
                            let rect = CGRect(x: x1 * sx, y: y1 * sy, width: (x2 - x1) * sx, height: (y2 - y1) * sy)
                            context.stroke(Path(rect), with: .color(.green), lineWidth: 2)
                            context.draw(Text("\(object.label) \(Int(((object.confidence ?? 0) * 100).rounded()))%").font(.caption.bold()).foregroundStyle(.white),
                                         at: CGPoint(x: rect.minX + 4, y: max(10, rect.minY - 8)), anchor: .leading)
                        }
                        for line in frame.ocr_evidence?.lines ?? [] {
                            guard let points = line.coordinates, points.count == 4, points.allSatisfy({ $0.count == 2 && $0.allSatisfy(\.isFinite) }) else { continue }
                            var path = Path()
                            path.addLines(points.map { CGPoint(x: $0[0] * sx, y: $0[1] * sy) }); path.closeSubpath()
                            context.stroke(path, with: .color(.yellow), lineWidth: 2)
                        }
                    }
                }
            }
            .accessibilityLabel("Stored view \(frame.id) (faces covered)")
    }
}

// MARK: - Help

struct LiveHelpView: View {
    @EnvironmentObject private var live: NativeLiveModel
    var body: some View {
        let language = live.language
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Text(LiveHelp.title(language)).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                    Text(LiveHelp.intro(language))
                    PremiumCard(spacing: 8) {
                        Text(LiveHelp.contents(language)).font(.headline).accessibilityAddTraits(.isHeader)
                        ForEach(LiveHelp.sections(language)) { section in
                            Button { withAnimation(live.prefs.reduceMotion ? nil : .default) { reader.scrollTo("help.\(section.id)", anchor: .top) } } label: {
                                Label { Text(section.title).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true) }
                                    icon: { Image(systemName: "chevron.forward").accessibilityHidden(true) }
                                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain).foregroundStyle(PremiumTheme.accent)
                        }
                    }
                    ForEach(LiveHelp.sections(language)) { section in
                        PremiumCard(spacing: 10) {
                            Text(section.title).font(.title2.bold()).accessibilityAddTraits(.isHeader)
                            ForEach(section.body, id: \.self) { Text($0).fixedSize(horizontal: false, vertical: true) }
                        }
                        .id("help.\(section.id)")      // distinct from the contents rows, which use section.id
                    }
                }
                .frame(maxWidth: 680).padding(20).frame(maxWidth: .infinity)
            }
            .premiumScreen()
        }
    }
}

// MARK: - Settings (web SettingsView): every control changes real behaviour

struct LiveSettingsView: View {
    @EnvironmentObject private var live: NativeLiveModel
    @State private var showsTools = false
    var body: some View {
        let t = live.text, p = live.prefs, sr = p.screenReader
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text(t.settingsTitle).font(.largeTitle.bold()).accessibilityAddTraits(.isHeader)
                section(t.sLanguage) {
                    LiveChoices(title: t.languageLabel, options: UILanguage.allCases.map { ($0, $0.name) },
                                selection: live.switchingLanguage ?? p.language, id: "settings.language") { live.selectLanguage($0) }
                        .disabled(live.switchingLanguage != nil || live.busy)
                    toggle(t.autoDetect, live.binding(\.autoDetect), id: "settings.autoDetect")
                }
                section(t.sSpeech) {
                    toggle(t.speakAnswersToggle, Binding(get: { p.speakAnswers && !sr }, set: { v in live.update { $0.speakAnswers = v } }), id: "settings.speakAnswers").disabled(sr)
                    hint(t.speakAnswersHint)
                    toggle(t.handsFreeToggle, live.binding(\.handsFree), id: "settings.handsFree")
                    toggle(t.cuesToggle, live.binding(\.cues), id: "settings.cues")
                    HStack {
                        Text(t.voiceChoice)
                        Spacer(minLength: 8)
                        Picker(t.voiceChoice, selection: live.binding(\.voiceIdentifier)) {
                            Text(t.voiceAutomatic).tag("")
                            Text(t.voiceLaptop).tag(LiveVoiceChoice.laptop)
                            ForEach(AVSpeechSynthesisVoice.speechVoices()
                                .filter { ["en","fr","ar"].contains(String($0.language.prefix(2))) && !$0.voiceTraits.contains(.isNoveltyVoice) }
                                .sorted { ($0.language, -$0.quality.rawValue, $0.name) < ($1.language, -$1.quality.rawValue, $1.name) }, id: \.identifier) { voice in
                                Text("\(voice.name) — \(voice.language) · \(AnswerSpeechService.qualityName(voice.quality))").tag(voice.identifier)
                            }
                        }.pickerStyle(.menu)
                    }
                    hint(t.voiceQualityHint)
                    Text(t.speechRate)
                    Slider(value: live.binding(\.speechRate), in: 0.3...0.65).accessibilityLabel(t.speechRate)
                    hint(t.shortcuts)
                }
                section(t.sWarnings) {
                    toggle(t.alertsToggle, live.binding(\.alertsOn), id: "settings.alerts")
                    toggle(t.speakAlertsToggle, Binding(get: { p.speakAlerts && !sr }, set: { v in live.update { $0.speakAlerts = v } }), id: "settings.speakAlerts")
                        .disabled(!p.alertsOn || sr)
                    LiveChoices(title: t.directionLabel, options: [("auto", t.directionAuto), ("forward", t.directionForward), ("unknown", t.directionUnknown)],
                                selection: p.facingAuto ? "auto" : p.facingForward ? "forward" : "unknown", id: "settings.direction") { value in
                        live.update { if value == "auto" { $0.facingAuto = true } else { $0.facingAuto = false;$0.facingForward = value == "forward" } }
                    }
                    hint(t.directionHint)
                }
                section(t.sScreenReader) {
                    toggle(t.screenReaderToggle, live.binding(\.screenReader), id: "settings.screenReader")
                    hint(t.screenReaderHint)
                }
                section(t.sDisplay) {
                    LiveChoices(title: t.theme, options: [(LivePreferences.Theme.system, t.themeSystem), (.light, t.themeLight), (.dark, t.themeDark)],
                                selection: p.theme, id: "settings.theme") { v in live.update { $0.theme = v } }
                    LiveChoices(title: t.textSize, options: [(LivePreferences.TextSize.standard, t.textStandard), (.large, t.textLarge), (.xlarge, t.textXlarge)],
                                selection: p.textSize, id: "settings.textSize") { v in live.update { $0.textSize = v } }
                    toggle(t.motion, live.binding(\.reduceMotion), id: "settings.reduceMotion")
                    hint(t.motionHint)
                    toggle(t.lowPower, live.binding(\.lowPower), id: "settings.lowPower")
                    hint(t.lowPowerHint)
                }
                section(t.sCamera) {
                    LiveChoices(title: t.cameraChoice, options: [(LivePreferences.CameraPosition.back, t.backCamera), (.front, t.frontCamera)],
                                selection: p.camera, id: "settings.camera") { v in live.update { $0.camera = v } }
                    toggle(t.showPreview, live.binding(\.showCamera), id: "settings.showCamera")
                    if live.isLive {
                        Button(t.testSound) { live.testSound() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary)).accessibilityIdentifier("settings.testSound")
                        if let result = live.testResult { hint(result) }
                    } else { hint(t.cameraLiveOnly) }
                }
                section(t.sConnection) {
                    Text(live.address.isEmpty ? "—" : live.address).environment(\.layoutDirection, .leftToRight)
                    Text(live.state.rawValue)
                    Button(t.testConnection) { live.testPairedConnection() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary)).disabled(!live.isPaired)
                    hint("HTTP liveness: \(live.backendReachable.map { $0 ? "Reachable" : "Unreachable" } ?? "Not checked or checking")")
                    if live.isPaired { Button(t.disconnect, role: .destructive) { live.stop(disconnect: true) }.buttonStyle(AccessibleActionStyle(emphasis: .secondary)) }
                }
                section(t.sPrivacy) {
                    Text(t.privacyText).fixedSize(horizontal: false, vertical: true)
                    if live.isLive { Button(t.stopDelete, role: .destructive) { live.stopLive() }.buttonStyle(AccessibleActionStyle(emphasis: .secondary)).accessibilityIdentifier("settings.stop") }
                    else { hint(t.notLive) }
                    if live.cleanupPending { Button(t.retryCleanup) { Task { await live.cleanup() } }.buttonStyle(AccessibleActionStyle(emphasis: .secondary)) }
                }
                section(t.sAdvanced) {
                    if live.isLive {
                        NavigationLink { LiveDiagnosticsView() } label: { Text(t.diagnostics) }
                            .buttonStyle(AccessibleActionStyle(emphasis: .secondary)).accessibilityIdentifier("native.diagnostics")
                    } else { hint(t.diagnosticsLiveOnly) }
                    if !live.isLive {
                        Button(t.developerTools) { showsTools = true }.buttonStyle(AccessibleActionStyle(emphasis: .secondary))
                            .accessibilityIdentifier("settings.developerTools")
                        hint(t.developerText)
                    }
                    hint("WorldOutLoud native integration · protocol 1.0")
                }
            }
            .frame(maxWidth: 680).padding(20).frame(maxWidth: .infinity)
        }
        .premiumScreen()
        .accessibilityIdentifier("settings.form")
        .fullScreenCover(isPresented: $showsTools) {
            NavigationStack { OpeningScreen(onClose: { showsTools = false }) }
        }
    }
    private func section<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        PremiumCard(spacing: 14) {
            Text(title).font(.title3.bold()).accessibilityAddTraits(.isHeader)
            content()
        }
    }
    private func toggle(_ title: String, _ value: Binding<Bool>, id: String) -> some View {
        Toggle(isOn: value) { Text(title).fixedSize(horizontal: false, vertical: true) }.accessibilityIdentifier(id)
    }
    private func hint(_ text: String) -> some View {
        Text(text).font(.footnote).foregroundStyle(PremiumTheme.secondaryText).fixedSize(horizontal: false, vertical: true)
    }
}

/// Radio choices like the web's (`role=radiogroup`): every label wraps at any text size and in every language,
/// unlike a segmented control, which truncates translated labels.
struct LiveChoices<Value: Hashable>: View {
    let title: String
    let options: [(Value, String)]
    let selection: Value
    let id: String
    let select: (Value) -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.headline).accessibilityAddTraits(.isHeader)
            ForEach(options.indices, id: \.self) { index in
                let (value, label) = options[index]
                let chosen = value == selection
                Button { if !chosen { select(value) } } label: {
                    HStack(alignment: .firstTextBaseline, spacing: 12) {
                        Image(systemName: chosen ? "largecircle.fill.circle" : "circle").foregroundStyle(PremiumTheme.accent)
                            .accessibilityHidden(true)
                        Text(label).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                    }
                    .padding(.vertical, 6)
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain).foregroundStyle(PremiumTheme.text)
                .accessibilityAddTraits(chosen ? .isSelected : [])
                .accessibilityIdentifier("\(id).\(value)")
            }
        }
    }
}

// MARK: - Diagnostics (web Diagnostics: supervisor details stay English)

struct LiveDiagnosticsView: View {
    @EnvironmentObject private var live: NativeLiveModel
    private static let decisions = ["not_obstacle_class": "not an obstacle type", "low_confidence": "confidence too low", "outside_forward_area": "outside the forward area",
        "already_announced": "already announced", "alert": "WARNING issued", "alert_closer": "WARNING (getting closer)", "candidate": "candidate",
        "person_not_verified": "not announced: no body shape found", "queued_next_frame": "queued for the next frame", "queued_after_recent_warning": "waiting: a warning was just spoken",
        "merged_with_identical_warning": "same sentence as another warning", "watching": "watched (may become relevant): quiet", "silent": "seen, not a hazard: quiet"]
    private static let checks = ["verified": "person verified (pose)", "no_pose": "no pose found", "no_body_structure": "no body shape (hand/arm/object?)",
        "not_interpreted_camera_moving_or_unknown": "growth ignored: camera moving", "not_interpreted_box_cut_off": "growth ignored: cut off by edge",
        "not_interpreted_inconsistent": "growth ignored: inconsistent", "direction_unknown": "camera direction not declared", "on_furniture": "on furniture, not the floor",
        "far_or_raised": "far or raised", "far": "far", "may_become_relevant": "may become relevant", "near": "near (floor contact low in view)", "approaching": "approaching", "very_close": "very close"]
    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { _ in form }
            .navigationTitle(live.text.diagnostics)
    }
    private var form: some View {
        let a = live.awareness, c = live.counts
        return Form {
            Section("Obstacle evidence on the latest frame") {
                if let a {
                    if a.candidates.isEmpty { Text(a.status == "unavailable" ? "No detection: frame unusable (\(a.reason ?? "—"))" : "The detector found no object on this frame") }
                    ForEach(Array(a.candidates.enumerated()), id: \.offset) { _, d in
                        Text("\(d.label) · \(Int(((d.confidence ?? 0) * 100).rounded()))% · \(d.position ?? "—") · \(Self.decisions[d.decision ?? ""] ?? d.decision ?? "—") · \(checks(d))")
                    }
                } else { Text("No frame analysed yet.") }
            }
            Section("Warnings and spoken output") {
                if live.warningLog.isEmpty { Text("No warning yet.") }
                ForEach(live.warningLog) { entry in Text("\(entry.at.formatted(date: .omitted, time: .standard)) · \(entry.outcome) · \(entry.text)") }
            }
            Section("Awareness") {
                row("Why no warning / last decision", hazard)
                row("Obstacle awareness", a.map { "\($0.status)\($0.reason.map { " (\($0))" } ?? "") · \($0.obstacles.map { "\($0.label) \($0.direction ?? "")" }.joined(separator: ", ").ifEmpty("none confirmed")) · detector \($0.detector_ms.map { String(format: "%.0f", $0) } ?? "—") ms · facing \($0.facing ?? "unknown") · frames usable/unusable \($0.stats.map { "\($0["usable"] ?? 0)/\($0["unusable"] ?? 0)" } ?? "—")" } ?? "—")
                row("Camera direction", "\(live.facingForward ? "forward" : "unknown")\(live.prefs.facingAuto ? " (automatic: \(live.prefs.camera.rawValue) camera)" : " (set by you)")")
                row("Camera motion", a?.camera.map { "\($0.steady == true ? "steady" : $0.reliable == true ? "moving" : "unknown (\($0.reason ?? "—"))")\($0.shift.map { String(format: " · shift %.1f%%", $0 * 100) } ?? "")" } ?? "—")
                row("Person check", a?.person_check ?? "—")
                row("Limited awareness", live.limitedReason ?? "none")
            }
            Section("Phone workload") {
                let seconds = max(1, Date().timeIntervalSince(live.startedAt ?? Date()))
                row("Camera", "\(live.resolution) · requested \(live.prefs.lowPower ? "960×540 at 24 fps (Low Power)" : "1280×720 at 30 fps")")
                row("Uploads", String(format: "%.1f/s · %.0f KB/s (%d KB per frame)", Double(live.sent) / seconds, Double(live.uploadedBytes) / 1024 / seconds, live.sent > 0 ? live.uploadedBytes / 1024 / live.sent : 0))
                row("Preview", live.prefs.lowPower ? "off (Low Power: server-redacted frames)" : "\(live.previewStats.state) · \(live.previewStats.fps) fps · Vision \(String(format: "%.1f", live.previewStats.detectMs)) ms, \(live.previewStats.faces) face(s) · \(String(format: "%.1f", live.previewStats.loopMs)) ms per frame · server regions \(Int(live.previewStats.serverAgeMs)) ms old · camera motion \(live.previewStats.motion)\(live.previewStats.mosaic > 0 ? " · \(live.previewStats.mosaic) frame(s)/s shown as a privacy mosaic" : "")")
                row("AI analysis", String(format: "%.1f/s", live.analysisRate))
                row("Tilt sensor", live.motionReading.pitch.map { "camera \($0 > 0 ? "+" : "")\(String(format: "%.1f", $0))° from level\(live.motionReading.moving.map { ", phone \($0 ? "moving" : "still")" } ?? "")" } ?? "no tilt reading (no sensor)")
                row("Screen awake", live.isLive ? "on (idle timer disabled)" : "—")
            }
            Section("Frames") {
                let n = live.processed - c.motion_blur - c.blur - c.plain - c.bright - c.dark
                row("Analysed", "\(live.processed): \(n) clear, \(c.motion_blur) motion-blurred, \(c.blur) blurred, \(c.plain) plain surface, \(c.bright) overexposed (all still checked for obstacles), \(c.dark) dark (not checked)")
                row("Memory", "\(c.skipped) not saved by design · \(live.stored) saved · \(c.detail) sent at full detail")
                row("Lost", "\(live.dropped): \(c.busy) laptop busy, \(c.network) network (\(c.timeout) timed out), \(c.failed) analysis failed · \(c.stale) late (> 3 s)")
                row("Transmitted / acknowledged", "\(live.sent) / \(live.acknowledged) · captured \(live.captured) · latest sequence \(live.lastSequence.map(String.init) ?? "—")")
                row("Last frame decision", live.lastReason ?? "—")
                row("Frame timing (server / round trip)", "\(live.timings.map { t in ["total","models","redact_encode","memory_store","awareness"].map { "\($0) \(t[$0].map { String(format: "%.0f", $0) } ?? "—")" }.joined(separator: " · ") } ?? "—") ms\(live.roundTrip.map { String(format: " · round trip %.0f ms", $0 * 1000) } ?? "")")
                row("Sharpness / baseline / floor", live.quality.map { "\($0.sharpness.map { String(format: "%.0f", $0) } ?? "—") / \($0.baseline.map { String(format: "%.0f", $0) } ?? "—") / \($0.sharpness_floor.map { String(format: "%.0f", $0) } ?? "—")" } ?? "—")
                row("Brightness", live.quality?.brightness.map { String(format: "%.0f", $0) } ?? "—")
                row("Current view age", live.evidenceAge.map { String(format: "%.1f s (limit 3 s)", $0) } ?? "—")
            }
            Section("Face privacy") {
                row("Latest frame", live.privacy.map { "\($0.status)\($0.status == "redacted" ? " · \($0.regions ?? 0) region(s) (\($0.faces ?? 0) face, \($0.pose_heads ?? 0) head, \($0.small_person_bands ?? 0) small person) · \($0.milliseconds.map { String(format: "%.0f", $0) } ?? "—") ms" : "") · session \($0.redacted_frames ?? 0) redacted / \($0.refused_frames ?? 0) refused" } ?? "—")
                row("Proposed masks", live.privacy?.candidates.map { $0.map { "\($0.source ?? "?")\($0.score.map { String(format: " %.2f", $0) } ?? "") \($0.kept == true ? "masked" : "rejected")" }.joined(separator: " · ") }?.ifEmpty("none") ?? "none")
                row("Preview status", live.privacyStatus)
            }
            Section("Voice and speech") {
                row("Microphone", live.micStatus.title)
                row("Last spoken reply (ms)", live.voiceTiming.map { "end-of-speech wait \($0.endSilenceMs) · request \($0.requestMs) (server \($0.serverMs.map(String.init) ?? "—"))\($0.firstPhraseMs.map { " · first sentence after \($0)" } ?? "") · answer to audio \($0.speechStartMs.map(String.init) ?? "—") · perceived wait \($0.perceivedMs.map(String.init) ?? "—")" } ?? "—")
                row("Question round trip", live.lastQuestionRoundTrip.map { String(format: "%.2f s", $0) } ?? "—")
                row("Speech output", live.speech.message)
                row("Playback voice", live.speech.lastVoice ?? "No answer played yet")
                row("Warning tone audio", live.player.lastState)
                if let answer = live.answer {
                    row("Last answer", "Whisper \(answer.speech_device ?? "—") · Qwen GPU \(answer.vision_gpu_fraction.map { "\(Int(($0 * 100).rounded()))%" } ?? "—") · source \(answer.answer_source ?? "—")")
                    if let perception = answer.perception {
                        row("Last answer frame", "objects \((perception.objects ?? []).map { "\($0.label) \(Int((($0.confidence ?? 0) * 100).rounded()))%" }.joined(separator: ", ").ifEmpty("none")) · text \((perception.ocr_text ?? "").ifEmpty("none"))")
                    }
                }
            }
            Section("Models and session") {
                let r = live.runtime
                row("Models (GPU / CPU)", r.map { r in "Qwen \(r.qwen_loaded == false ? "not loaded" : r.qwen_gpu_fraction.map { $0 >= 0.99 ? "fully on GPU" : "\(Int(((1 - $0) * 100).rounded()))% on CPU (slow answers)" } ?? "unknown") · Whisper \(r.whisper?.model ?? "not loaded") on \(r.whisper?.device ?? "—")\(r.whisper?.gpu_allowed == false ? " (GPU given to Qwen)" : "")\((r.notes ?? []).suffix(3).map { " · \($0.text)" }.joined())" } ?? "—")
                row("Power", r?.power.map { $0.on_battery == true ? "on battery (\($0.battery_percent.map { String(format: "%.0f", $0) } ?? "?")%): GPU throttled, answers much slower" : $0.on_battery == false ? "mains power" : "unknown" } ?? "—")
                row("Detector / OCR", "\(live.sessionStatus?.detector == "yolo26n" ? "YOLO26n" : live.sessionStatus?.detector ?? "—") · OCR \(live.sessionStatus.map { $0.ocr_enabled ? "configured; accuracy unverified" : "off" } ?? "—") · text \(live.switchingLanguage != nil ? "updating…" : live.language.name)")
                row("Memory", "\(live.stored) saved frames · \(live.frames.count) listed · \(live.events.count) remembered texts")
                row("Latest saved frame", live.frames.first.map { "\($0.sampled_at ?? "—"): \($0.objects.map(\.label).joined(separator: ", ").ifEmpty("no objects")) · \(($0.ocr_text ?? "").ifEmpty("no text"))" } ?? "—")
                row("Connection", "\(live.connectionLost ? "lost: retrying uploads every 2 s (stops after ~20 s)" : live.isLive ? "ok" : "—") · \(live.address)")
                row("Backend liveness", live.backendReachable.map { $0 ? "Reachable" : "Unreachable" } ?? "Unknown — liveness does not establish model readiness")
                row("Session expires", live.sessionExpiry)
                row("Last error", live.lastError ?? "None recorded")
            }
        }
    }
    private func row(_ title: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) { Text(title).font(.footnote.weight(.semibold)); Text(value).font(.footnote) }
            .accessibilityElement(children: .combine)
    }
    private func checks(_ d: NativeCandidate) -> String {
        [d.risk.map { "\($0) priority" }, d.risk_reason.map { Self.checks[$0] ?? $0 }, d.on_surface == true ? "on furniture" : nil,
         d.verification.map { Self.checks[$0] ?? $0 }, d.kind == "near_field" ? "very close: no class named" : nil, d.growth.map { Self.checks[$0] ?? $0 }]
            .compactMap { $0 }.joined(separator: " · ").ifEmpty("—")
    }
    private var hazard: String {
        guard let h = live.awareness?.hazard else { return "—" }
        var text = h.why_silent ?? ((h.alerts ?? []).isEmpty ? "—" : "warning #\((h.alerts ?? []).map(String.init).joined(separator: ", #")) generated")
        text += " · detected \(h.detected ?? 0) · proximity evidence: \((h.with_proximity_evidence ?? []).joined(separator: ", ").ifEmpty("none")) · confirmed: \((h.confirmed_hazards ?? []).joined(separator: ", ").ifEmpty("none"))"
        if let e = h.expansion { text += " · view expansion \(e.scale.map { String(format: "%.3f", $0) } ?? "—")\(e.reliable == false ? " (unreliable)" : "")\(e.flat == true ? " FLAT" : "")" }
        if let ttc = live.awareness?.looming?.ttc { text += String(format: " · time to contact %.1f s", ttc) }
        return text
    }
}

private extension String { func ifEmpty(_ fallback: String) -> String { isEmpty ? fallback : self } }
