// Draws the Hearth desktop wallpaper: a warm near-black mesh of copper, ember and amber light across
// the whole screen, and the brand (H mark, HEARTH, the copper-ruled sub-label) settled in the bottom left.
// Usage: swiftc -O -o wallpaper desktop/wallpaper.swift && ./wallpaper OUT.png [WIDTH HEIGHT [BOTTOM [SCALE]]]   (defaults to 3456x2234)
// BOTTOM: pixels from the bottom edge to the brand, e.g. to tuck it under desktop panels on a portrait monitor.
// SCALE: the brand's size relative to the default, e.g. 0.65 on a narrow portrait monitor.
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else { print("usage: wallpaper.swift OUT.png [WIDTH HEIGHT]"); exit(1) }
let W = args.count >= 4 ? Int(args[2])! : 3456, H = args.count >= 4 ? Int(args[3])! : 2234
let w = CGFloat(W), h = CGFloat(H)

func rgb(_ hex: UInt32, _ a: CGFloat = 1) -> NSColor {
    NSColor(srgbRed: CGFloat(hex >> 16 & 0xff) / 255, green: CGFloat(hex >> 8 & 0xff) / 255, blue: CGFloat(hex & 0xff) / 255, alpha: a)
}
let BG = rgb(0x0e0e0c), INK = 0xedebe4 as UInt32, DIM = 0xa3a199 as UInt32, COPPER = 0xe2773d as UInt32, AMBER = 0xe9a83a as UInt32

// Draw in 16 bits per channel so the faint gradients stay smooth, then dither down to 8 bits.
let hi = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: W, pixelsHigh: H, bitsPerSample: 16, samplesPerPixel: 4,
                          hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: hi)
let cg = NSGraphicsContext.current!.cgContext  // origin bottom left, 1 unit = 1 pixel
BG.setFill(); CGRect(x: 0, y: 0, width: w, height: h).fill()

// Mesh: soft elliptical blooms. Positions are fractions of the screen, measured from the bottom left.
func bloom(_ x: CGFloat, _ y: CGFloat, _ rx: CGFloat, _ ry: CGFloat, _ hex: UInt32, _ a: CGFloat) {
    let stops: [(CGFloat, CGFloat)] = [(0, 1), (0.3, 0.62), (0.6, 0.24), (0.85, 0.06), (1, 0)]
    let g = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                       colors: stops.map { rgb(hex, a * $0.1).cgColor } as CFArray, locations: stops.map { $0.0 })!
    cg.saveGState()
    cg.translateBy(x: x * w, y: y * h); cg.scaleBy(x: rx * w, y: ry * h)
    cg.drawRadialGradient(g, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 1, options: [])
    cg.restoreGState()
}
bloom(0.66, 1.04, 0.66, 0.70, COPPER, 0.2)     // the page's glow, top right of centre
bloom(0.98, 0.50, 0.34, 0.60, AMBER, 0.06)  // amber along the right edge
bloom(0.40, 0.48, 0.60, 0.55, INK, 0.03)       // smoke: lifts the middle off flat black
bloom(0.70, 0.12, 0.40, 0.34, 0x8a3a1c, 0.1)   // low ember, bottom right of centre
bloom(0.04, -0.06, 0.56, 0.68, 0xb4512a, 0.2)  // ember pooled under the brand
bloom(0.16, 0.12, 0.30, 0.24, COPPER, 0.06)
// Vignette: corners fall back into the dark.
do {
    let g = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                       colors: [rgb(0, 0).cgColor, rgb(0, 0).cgColor, rgb(0x050504, 0.45).cgColor] as CFArray, locations: [0, 0.55, 1])!
    cg.saveGState(); cg.translateBy(x: w / 2, y: h / 2); cg.scaleBy(x: w * 0.72, y: h * 0.78)
    cg.drawRadialGradient(g, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 1, options: [.drawsAfterEndLocation])
    cg.restoreGState()
}

let u = h / 2234                                   // 1 at the 16" panel's native height
let margin = 128 * u
let b = u * (args.count >= 6 ? CGFloat(Double(args[5])!) : 1)  // brand scale
let marginY = args.count >= 5 ? CGFloat(Double(args[4])!)
    : H > W ? h * 0.17 : margin                    // portrait: clear of the iPhone's lock screen buttons and dock

// Mesh: a hairline grid anchored on the brand's margin, heavier every fourth line with a cross where
// those meet, faded out toward the edges so it reads as light on a surface rather than a ruled sheet.
do {
    let cell = 112 * u, ink = rgb(INK)
    cg.beginTransparencyLayer(auxiliaryInfo: nil)
    let first = { (o: CGFloat) in o - (o / cell).rounded(.down) * cell }
    var i = Int(((first(margin) - margin) / cell).rounded())
    var x = first(margin)
    while x < w {
        ink.withAlphaComponent(i % 4 == 0 ? 0.075 : 0.04).setFill()
        CGRect(x: x - u, y: 0, width: 2 * u, height: h).fill()
        x += cell; i += 1
    }
    i = Int(((first(marginY) - marginY) / cell).rounded())
    var y = first(marginY)
    while y < h {
        ink.withAlphaComponent(i % 4 == 0 ? 0.075 : 0.04).setFill()
        CGRect(x: 0, y: y - u, width: w, height: 2 * u).fill()
        y += cell; i += 1
    }
    rgb(COPPER, 0.35).setFill()
    let major = cell * 4, arm = 9 * u
    var cx = margin.truncatingRemainder(dividingBy: major)
    while cx < w {
        var cy = marginY.truncatingRemainder(dividingBy: major)
        while cy < h {
            CGRect(x: cx - arm, y: cy - u, width: arm * 2, height: 2 * u).fill()
            CGRect(x: cx - u, y: cy - arm, width: 2 * u, height: arm * 2).fill()
            cy += major
        }
        cx += major
    }
    // Fade: full near the copper light, gone by the edges.
    cg.setBlendMode(.destinationIn)
    let fade = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB),
                          colors: [rgb(0, 1).cgColor, rgb(0, 0.55).cgColor, rgb(0, 0).cgColor] as CFArray, locations: [0, 0.45, 1])!
    cg.saveGState(); cg.translateBy(x: 0.6 * w, y: 0.62 * h); cg.scaleBy(x: 0.72 * w, y: 0.8 * h)
    cg.drawRadialGradient(fade, startCenter: .zero, startRadius: 0, endCenter: .zero, endRadius: 1, options: [])
    cg.restoreGState()
    cg.setBlendMode(.normal)
    cg.endTransparencyLayer()
}

// Brand, bottom left. Sizes follow the page's sidebar (logo 19px, labels 8.5px) at wallpaper scale.
// Michroma or nothing: a silent fallback would draw a different logo on some Macs. A font installed
// moments ago may not be listed yet, so load the file directly before giving up.
func michroma(_ size: CGFloat) -> NSFont {
    if let font = NSFont(name: "Michroma", size: size) { return font }
    let file = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Fonts/Michroma-Regular.ttf")
    CTFontManagerRegisterFontsForURL(file as CFURL, .process, nil)
    guard let font = NSFont(name: "Michroma", size: size) else {
        print("Michroma isn't installed: brew install --cask font-michroma")
        exit(1)
    }
    return font
}
let logoFont = michroma(58 * b), labelFont = michroma(17 * b)
// Michroma has one weight: a negative stroke width fills the letters and thickens their outline.
func text(_ s: String, _ font: NSFont, _ hex: UInt32, _ tracking: CGFloat, weight: CGFloat) -> NSAttributedString {
    NSAttributedString(string: s, attributes: [.font: font, .foregroundColor: rgb(hex), .kern: font.pointSize * tracking, .strokeColor: rgb(hex), .strokeWidth: -weight])
}
// Faded as one layer, so the stroke and fill don't add up to a double edge where they overlap.
func draw(_ s: NSAttributedString, x: CGFloat, y: CGFloat, alpha: CGFloat) {
    cg.saveGState(); cg.setAlpha(alpha); cg.beginTransparencyLayer(auxiliaryInfo: nil)
    s.draw(at: NSPoint(x: x, y: y))
    cg.endTransparencyLayer(); cg.restoreGState()
}
let logo = text("HEARTH", logoFont, INK, 0.42, weight: 6)
let sub1 = text("HOME SYSTEMS", labelFont, INK, 0.16, weight: 3)
let sub2 = text("HRTH-01 / HOME", labelFont, DIM, 0.16, weight: 3)
let lineH = labelFont.ascender - labelFont.descender
let subGap = 6 * b, subH = lineH * 2 + subGap
let blockGap = 22 * b, capH = logoFont.capHeight
let blockH = subH + blockGap + capH                // from the sub-label's bottom to the logo's cap line

// H mark (static/icon.svg geometry, 64-unit grid, y down), sized so the H stems span the text block.
let k = blockH / 28, markX = margin, markTop = marginY + blockH + 18 * k
func mark(_ x: CGFloat, _ y: CGFloat, _ mw: CGFloat, _ mh: CGFloat, _ c: NSColor) {
    c.setFill(); CGRect(x: markX + x * k, y: markTop - (y + mh) * k, width: mw * k, height: mh * k).fill()
}
mark(6, 6, 14, 3, rgb(COPPER)); mark(6, 6, 3, 10, rgb(COPPER))
for (x, y, mw, mh) in [(18, 18, 6, 28), (40, 18, 6, 28), (24, 29, 16, 6)] as [(CGFloat, CGFloat, CGFloat, CGFloat)] {
    mark(x, y, mw, mh, rgb(INK, 0.72))
}

let textX = markX + 58 * k
// Logo: baseline sits on the top of the block, so its cap line meets the H's top.
draw(logo, x: textX - 2 * b, y: marginY + subH + blockGap + logoFont.descender, alpha: 0.9)
// Sub-label: copper 2px rule on the left, as .brand-sub.
rgb(COPPER).setFill(); CGRect(x: textX, y: marginY, width: 4 * b, height: subH).fill()
let subX = textX + 22 * b
draw(sub2, x: subX, y: marginY, alpha: 0.55)
draw(sub1, x: subX, y: marginY + lineH + subGap, alpha: 0.78)
NSGraphicsContext.current = nil

// Dither to 8 bits with a little film grain: no banding, and the black reads as a surface rather than a void.
let lo = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: W, pixelsHigh: H, bitsPerSample: 8, samplesPerPixel: 3,
                          hasAlpha: false, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: W * 3, bitsPerPixel: 24)!
let src = hi.bitmapData!.withMemoryRebound(to: UInt16.self, capacity: hi.bytesPerRow / 2 * H) { $0 }
let dst = lo.bitmapData!, rowWords = hi.bytesPerRow / 2
var seed: UInt32 = 0x48525448
for y in 0..<H {
    for x in 0..<W {
        seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5
        let n = Float(seed & 0xffff) / 65535 + Float(seed >> 16 & 0xffff) / 65535 - 1   // triangular, -1...1
        for c in 0..<3 {
            let v = Float(src[y * rowWords + x * 4 + c]) / 257 + n * 1.1
            dst[y * W * 3 + x * 3 + c] = UInt8(max(0, min(255, v.rounded())))
        }
    }
}
lo.size = NSSize(width: W, height: H)
let out = URL(fileURLWithPath: args[1])
try FileManager.default.createDirectory(at: out.deletingLastPathComponent(), withIntermediateDirectories: true)
try lo.representation(using: .png, properties: [:])!.write(to: out)
print("wrote \(out.path) (\(W)x\(H))")
