import SwiftUI

/// WorldOutLoud Ocean Design System. Opaque semantic surfaces keep text readable
/// with Reduce Transparency and Increase Contrast, including over camera content.
enum PremiumTheme {
  static let navy = Color(red: 7 / 255, green: 29 / 255, blue: 54 / 255)
  static let teal = Color(red: 32 / 255, green: 201 / 255, blue: 232 / 255)
  static let background = adaptive(light: 0xEAF8FF, dark: 0x071D36)
  static let surface = adaptive(light: 0xFFFFFF, dark: 0x15243A)
  static let secondarySurface = adaptive(light: 0xDCEFF8, dark: 0x20334B)
  static let controlSurface = adaptive(light: 0x15243A, dark: 0x20334B)
  static let controlText = Color(red: 245 / 255, green: 248 / 255, blue: 1)
  static let disabledControlText = Color(red: 189 / 255, green: 202 / 255, blue: 220 / 255)
  static let text = adaptive(light: 0x10263E, dark: 0xEAF8FF)
  static let secondaryText = adaptive(light: 0x46566E, dark: 0xBDCADC)
  static let accent = adaptive(light: 0x075D9E, dark: 0x20C9E8)
  static let error = adaptive(light: 0xA52135, dark: 0xFFB3BB)
  static let border = adaptive(light: 0x46566E, dark: 0xBDCADC)

  static let ocean = Color(red: 18 / 255, green: 100 / 255, blue: 181 / 255)
  static let aqua = Color(red: 189 / 255, green: 239 / 255, blue: 247 / 255)
  static let hero = LinearGradient(colors: [navy, ocean], startPoint: .topLeading, endPoint: .bottomTrailing)

  enum Space {
    static let small: CGFloat = 8
    static let medium: CGFloat = 16
    static let page: CGFloat = 24
    static let section: CGFloat = 32
  }
  enum Radius {
    static let control: CGFloat = 18
    static let card: CGFloat = 24
  }
  enum TypeStyle {
    static let title: Font = .largeTitle.weight(.bold)
    static let heading: Font = .title2.weight(.bold)
    static let body: Font = .body
    static let caption: Font = .subheadline
  }
  private static func adaptive(light: UInt32, dark: UInt32) -> Color {
    Color(
      uiColor: UIColor { traits in
        let value = traits.userInterfaceStyle == .dark ? dark : light
        return UIColor(
          red: CGFloat((value >> 16) & 255) / 255,
          green: CGFloat((value >> 8) & 255) / 255,
          blue: CGFloat(value & 255) / 255, alpha: 1)
      })
  }
}

struct PremiumCard<Content: View>: View {
  var padding: CGFloat = PremiumTheme.Space.page
  var spacing: CGFloat = PremiumTheme.Space.medium
  @ViewBuilder var content: Content
  var body: some View {
    VStack(alignment: .leading, spacing: spacing) { content }
      .frame(maxWidth: .infinity, alignment: .leading)
      .padding(padding)
      .background(
        PremiumTheme.surface, in: RoundedRectangle(cornerRadius: PremiumTheme.Radius.card)
      )
      .overlay(
        RoundedRectangle(cornerRadius: PremiumTheme.Radius.card)
          .strokeBorder(PremiumTheme.border.opacity(0.45), lineWidth: 1)
      )
      .accessibilityElement(children: .contain)
  }
}

struct PremiumHeader: View {
  let title: String
  let subtitle: String
  let symbol: String
  var compact = false
  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      if !compact {
        Image(systemName: symbol).font(.title).foregroundStyle(PremiumTheme.accent)
          .frame(width: 60, height: 60)
          .background(PremiumTheme.secondarySurface, in: RoundedRectangle(cornerRadius: 18))
          .accessibilityHidden(true)
      }
      Text(title).font(compact ? PremiumTheme.TypeStyle.heading : PremiumTheme.TypeStyle.title)
        .accessibilityAddTraits(.isHeader)
      Text(subtitle).foregroundStyle(PremiumTheme.secondaryText)
        .fixedSize(horizontal: false, vertical: true)
    }
    .frame(maxWidth: .infinity, alignment: .leading)
  }
}

struct PremiumStatus: View {
  @Environment(\.dynamicTypeSize) private var dynamicTypeSize
  let text: String
  var symbol = "circle.inset.filled"
  var isError = false
  var identifier = ""
  var body: some View {
    HStack(alignment: .top, spacing: 10) {
      if !dynamicTypeSize.isAccessibilitySize {
        Image(systemName: symbol).accessibilityHidden(true)
      }
      Text(verbatim: text).lineLimit(nil)
        .layoutPriority(1)
        .accessibilityIdentifier(identifier)
    }
    .font(.headline)
    .foregroundStyle(isError ? PremiumTheme.error : PremiumTheme.accent)
    .padding(12).frame(maxWidth: .infinity, alignment: .leading)
    .background(PremiumTheme.secondarySurface, in: RoundedRectangle(cornerRadius: 16))
  }
}

struct PremiumNotice: View {
  let text: String
  var symbol = "info.circle"
  var isError = false
  var body: some View {
    Label {
      Text(text).fixedSize(horizontal: false, vertical: true)
    } icon: {
      Image(systemName: symbol).accessibilityHidden(true)
    }
    .foregroundStyle(isError ? PremiumTheme.error : PremiumTheme.secondaryText)
    .padding(16).frame(maxWidth: .infinity, alignment: .leading)
    .background(PremiumTheme.surface, in: RoundedRectangle(cornerRadius: 16))
  }
}

/// Animated decoration only: status text remains the source of recording state.
struct RecordingVisual: View {
  let isRecording: Bool
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  var body: some View {
    TimelineView(.animation(minimumInterval: 0.15, paused: !isRecording || reduceMotion)) {
      context in
      let phase = context.date.timeIntervalSinceReferenceDate
      HStack(spacing: 6) {
        ForEach(0..<13) { index in
          Capsule().fill(PremiumTheme.accent)
            .frame(
              width: 6,
              height: isRecording
                ? 18 + 28 * abs(sin(phase * 3 + Double(index))) : 12)
        }
      }
      .frame(maxWidth: .infinity).frame(height: 64)
    }
    .accessibilityHidden(true)
  }
}

struct PremiumIconButtonStyle: ButtonStyle {
  func makeBody(configuration: Configuration) -> some View {
    configuration.label.font(.title3.weight(.semibold))
      .frame(minWidth: 48, minHeight: 48)
      .foregroundStyle(PremiumTheme.text)
      .background(PremiumTheme.secondarySurface, in: RoundedRectangle(cornerRadius: 16))
  }
}

extension View {
  func premiumScreen() -> some View {
    self.font(PremiumTheme.TypeStyle.body).foregroundStyle(PremiumTheme.text)
      .tint(PremiumTheme.accent).background(PremiumTheme.background)
  }
}

#Preview("Light · components") {
  ScrollView {
    VStack(spacing: 24) {
      PremiumHeader(title: "WorldOutLoud", subtitle: "AI Visual Assistant", symbol: "viewfinder")
      PremiumCard {
        PremiumStatus(text: "Ready to record")
        RecordingVisual(isRecording: false)
        Button("Start Camera", systemImage: "camera.fill") {}.buttonStyle(AccessibleActionStyle())
      }
      PremiumNotice(
        text: "Your recording stays local until you choose to send it.", symbol: "lock.shield")
    }.padding(24)
  }.premiumScreen().preferredColorScheme(.light)
}
#Preview("Dark · largest text") {
  ScrollView {
    PremiumCard {
      PremiumHeader(
        title: "Voice Question", subtitle: "Ask about a single snapshot.", symbol: "mic.fill")
      PremiumStatus(text: "Recording unavailable", symbol: "exclamationmark.circle", isError: true)
      Button("Record Again") {}.buttonStyle(AccessibleActionStyle())
    }.padding(24)
  }.premiumScreen().preferredColorScheme(.dark).dynamicTypeSize(.accessibility5)
}

/// System navigation owns its own hit regions, safe area and accessibility bounds.
struct PremiumNavigationChrome: ViewModifier {
  let title: String
  let backIdentifier: String
  let onBack: () -> Void
  func body(content: Content) -> some View {
    content
      .navigationTitle(title)
      .navigationBarTitleDisplayMode(.inline)
      .navigationBarBackButtonHidden(true)
      .toolbar(.visible, for: .navigationBar)
      .toolbarBackground(PremiumTheme.background, for: .navigationBar)
      .toolbarBackground(.visible, for: .navigationBar)
      .toolbar {
        ToolbarItem(placement: .topBarLeading) {
          Button("Back", systemImage: "chevron.left", action: onBack)
            .accessibilityIdentifier(backIdentifier)
        }
      }
  }
}

struct PremiumChrome: ViewModifier {
  @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
  @Environment(\.colorSchemeContrast) private var contrast
  @ViewBuilder func body(content: Content) -> some View {
    if reduceTransparency || contrast == .increased {
      content.background(PremiumTheme.secondarySurface, in: RoundedRectangle(cornerRadius: 16))
    } else if #available(iOS 26.0, *) {
      content.glassEffect(.regular, in: RoundedRectangle(cornerRadius: 16))
    } else {
      content.background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
    }
  }
}

/// Fade only the answer surface; do not animate the scroll content's geometry.
struct PremiumAnswerReveal: ViewModifier {
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @State private var revealed = false
  func body(content: Content) -> some View {
    content.opacity(reduceMotion || revealed ? 1 : 0)
      .onAppear {
        withAnimation(reduceMotion ? nil : .easeOut(duration: 0.18)) { revealed = true }
      }
  }
}

/// Presentation-only speech actions. The owning view supplies every engine action.
struct PremiumSpeechActions: View {
  let horizontal: Bool
  let compact: Bool
  let isSpeaking: Bool
  let onSpeak: () -> Void
  let onStop: () -> Void
  let onReplay: () -> Void

  var body: some View {
    let layout =
      horizontal
      ? AnyLayout(HStackLayout(alignment: .top, spacing: 8))
      : AnyLayout(VStackLayout(alignment: .leading, spacing: 12))
    layout {
      Button(action: onSpeak) {
        actionLabel("Speak", full: "Speak Answer", symbol: "speaker.wave.2.fill")
      }
      .buttonStyle(AccessibleActionStyle()).disabled(isSpeaking)
      .accessibilityLabel("Speak Answer").accessibilityIdentifier("speech.speak")
      .accessibilityHint("Reads the AI answer using the selected iOS voice.")
      .frame(maxWidth: .infinity)
      Button(action: onStop) { actionLabel("Stop", full: "Stop Speaking", symbol: "stop.fill") }
        .buttonStyle(AccessibleActionStyle(emphasis: .secondary)).disabled(!isSpeaking)
        .accessibilityLabel("Stop Speaking").accessibilityIdentifier("speech.stop")
        .frame(maxWidth: .infinity)
      Button(action: onReplay) {
        actionLabel("Replay", full: "Replay Answer", symbol: "arrow.counterclockwise")
      }
      .buttonStyle(AccessibleActionStyle(emphasis: .secondary))
      .accessibilityLabel("Replay Answer").accessibilityIdentifier("speech.replay")
      .accessibilityHint("Starts the answer again from the beginning, stopping any current speech.")
      .frame(maxWidth: .infinity)
    }
  }

  @ViewBuilder private func actionLabel(_ short: String, full: String, symbol: String) -> some View
  {
    if compact { Text(short) } else { Label(full, systemImage: symbol) }
  }
}

/// Decorative identity, never an audio meter. The owner supplies actual state.
struct OceanAssistantOrb: View {
  enum Phase { case idle, listening, processing, speaking }
  var phase: Phase = .idle
  var size: CGFloat = 100
  @Environment(\.accessibilityReduceMotion) private var reduceMotion
  @Environment(\.scenePhase) private var scenePhase
  @State private var breathing = false

  var body: some View {
    ZStack {
      Circle().fill(PremiumTheme.teal.opacity(0.18)).blur(radius: 12)
      Circle()
        .fill(RadialGradient(colors: [PremiumTheme.aqua, PremiumTheme.teal,
                                     PremiumTheme.ocean, PremiumTheme.navy],
                             center: .topLeading, startRadius: 0, endRadius: size))
        .padding(10)
        .overlay(Circle().stroke(PremiumTheme.aqua.opacity(0.8), lineWidth: 2).padding(10))
        .shadow(color: PremiumTheme.teal.opacity(0.5), radius: 14)
      HStack(spacing: size * 0.12) {
        Capsule().frame(width: size * 0.065, height: size * 0.21)
        Capsule().frame(width: size * 0.065, height: size * 0.21)
      }.foregroundStyle(.white).shadow(color: .white.opacity(0.7), radius: 6)
    }
    .frame(width: size, height: size)
    .scaleEffect(breathing && !reduceMotion && scenePhase == .active ? (phase == .idle ? 1.025 : 1.06) : 1)
    .animation(reduceMotion || scenePhase != .active ? nil :
      .easeInOut(duration: phase == .idle ? 2.8 : 1.2).repeatForever(autoreverses: true), value: breathing)
    .onAppear { breathing = !reduceMotion }
    .onDisappear { breathing = false }
    .onChange(of: reduceMotion) { _, reduced in breathing = !reduced }
    .onChange(of: scenePhase) { _, state in breathing = state == .active && !reduceMotion }
    .accessibilityHidden(true)
  }
}

struct OceanQuickActionLabel: View {
  let title: String
  let detail: String
  let symbol: String
  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      Image(systemName: symbol).font(.title2.weight(.semibold))
        .foregroundStyle(PremiumTheme.accent).frame(width: 48, height: 48)
        .background(PremiumTheme.secondarySurface, in: RoundedRectangle(cornerRadius: 15))
        .accessibilityHidden(true)
      Text(title).font(.headline).foregroundStyle(PremiumTheme.text)
      Text(detail).font(.subheadline).foregroundStyle(PremiumTheme.secondaryText)
    }
    .fixedSize(horizontal: false, vertical: true)
    .frame(maxWidth: .infinity, minHeight: 132, alignment: .topLeading)
    .padding(18)
    .background(PremiumTheme.surface, in: RoundedRectangle(cornerRadius: 24))
    .overlay(RoundedRectangle(cornerRadius: 24).strokeBorder(PremiumTheme.border.opacity(0.3)))
    .contentShape(RoundedRectangle(cornerRadius: 24))
  }
}
