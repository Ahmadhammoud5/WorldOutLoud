import SwiftUI

struct AccessibleActionStyle: ButtonStyle {
  enum Emphasis { case primary, secondary }
  var emphasis: Emphasis = .primary
  @Environment(\.isEnabled) private var isEnabled
  @Environment(\.accessibilityReduceMotion) private var reduceMotion

  func makeBody(configuration: Configuration) -> some View {
    configuration.label
      .font(.body.weight(.semibold))
      .multilineTextAlignment(.center)
      .fixedSize(horizontal: false, vertical: true)
      .foregroundStyle(
        isEnabled && emphasis == .primary
          ? PremiumTheme.navy
          : (isEnabled ? PremiumTheme.controlText : PremiumTheme.disabledControlText)
      )
      .padding(.horizontal, 20).padding(.vertical, 16)
      .frame(maxWidth: .infinity, minHeight: 56)
      .background(
        isEnabled && emphasis == .primary ? PremiumTheme.aqua : PremiumTheme.controlSurface,
        in: RoundedRectangle(cornerRadius: PremiumTheme.Radius.control)
      )
      .overlay(
        RoundedRectangle(cornerRadius: PremiumTheme.Radius.control)
          .strokeBorder(
            isEnabled && emphasis == .primary ? PremiumTheme.accent : PremiumTheme.border,
            lineWidth: 2)
      )
      // State colors change immediately; only the outer press scale animates.
      .transaction { $0.animation = nil }
      .scaleEffect(configuration.isPressed && !reduceMotion ? 0.98 : 1)
      .animation(reduceMotion ? nil : .easeOut(duration: 0.16), value: configuration.isPressed)
  }
}
