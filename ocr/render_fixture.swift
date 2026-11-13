// Synthetic fixture renderer for the opt-in multilingual OCR smoke test.
// AppKit/CoreText handles Arabic shaping and bidi layout from logical Unicode.
import AppKit
import CoreText
import Foundation

guard CommandLine.arguments.count == 3 else {
    fatalError("Usage: render_fixture input.json output.png")
}
let data = try Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1]))
let input = try JSONSerialization.jsonObject(with: data) as! [String: Any]
let lines = input["lines"] as! [String]
let rtl = input["rtl"] as? Bool ?? false
let width = 1400, height = 560
let font = NSFont(name: input["font"] as? String ?? "Arial", size: input["font_size"] as? CGFloat ?? 90)!
let bitmap = NSBitmapImageRep(
    bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height,
    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
    isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
let context = NSGraphicsContext(bitmapImageRep: bitmap)!
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = context
NSColor.white.setFill()
NSRect(x: 0, y: 0, width: width, height: height).fill()
let paragraph = NSMutableParagraphStyle()
paragraph.baseWritingDirection = rtl ? .rightToLeft : .leftToRight
paragraph.alignment = rtl ? .right : .left
paragraph.lineBreakMode = .byClipping
var glyphCounts: [Int] = []
for (index, text) in lines.enumerated() {
    let attributes: [NSAttributedString.Key: Any] = [
        .font: font, .foregroundColor: NSColor.black, .paragraphStyle: paragraph]
    let attributed = NSAttributedString(string: text, attributes: attributes)
    glyphCounts.append(CTLineGetGlyphCount(CTLineCreateWithAttributedString(attributed)))
    attributed.draw(in: NSRect(x: 65, y: height - 155 - index * 170, width: width - 130, height: 140))
}
NSGraphicsContext.restoreGraphicsState()
let png = bitmap.representation(using: .png, properties: [:])!
try png.write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
let metadata: [String: Any] = [
    "renderer": "AppKit/CoreText", "font": font.fontName, "font_size": font.pointSize,
    "size": [width, height], "rtl": rtl, "lines": lines, "glyph_counts": glyphCounts]
let result = try JSONSerialization.data(withJSONObject: metadata, options: [.sortedKeys])
print(String(data: result, encoding: .utf8)!)
