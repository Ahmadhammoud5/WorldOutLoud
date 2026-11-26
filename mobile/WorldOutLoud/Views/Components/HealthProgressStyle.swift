import SwiftUI

// Indeterminate progress with a fully opaque icon/label instead of the circular
// spinner's fading spokes. It conveys pending work without inventing a percent.
struct HealthProgressStyle: ProgressViewStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 12) {
            Image(systemName: "arrow.triangle.2.circlepath").accessibilityHidden(true)
            configuration.label
        }.padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(PremiumTheme.secondarySurface, in: RoundedRectangle(cornerRadius: 16))
            .foregroundStyle(PremiumTheme.accent)
    }
}
