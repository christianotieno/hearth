// The Hearth screen saver: the wallpaper, drifting slowly in and out while an ember glow breathes
// under the brand. Core Animation does the work, so it stays cheap and nothing sits still for long.
// Built and installed by desktop/install-saver.sh, which puts the wallpaper in the bundle's Resources.
import QuartzCore
import ScreenSaver

@objc(HearthSaverView)
final class HearthSaverView: ScreenSaverView {
    private let image = CALayer()
    private let ember = CAGradientLayer()

    override init?(frame: NSRect, isPreview: Bool) {
        super.init(frame: frame, isPreview: isPreview)
        animationTimeInterval = 1  // nothing to draw per frame

        let root = CALayer()
        root.backgroundColor = CGColor(srgbRed: 0.055, green: 0.055, blue: 0.047, alpha: 1)
        image.frame = bounds
        image.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        image.contentsGravity = .resizeAspectFill
        image.contents = Bundle(for: Self.self).image(forResource: "wallpaper")
        root.addSublayer(image)

        ember.frame = bounds
        ember.autoresizingMask = [.layerWidthSizable, .layerHeightSizable]
        ember.type = .radial
        ember.startPoint = CGPoint(x: 0.1, y: 0.05)
        ember.endPoint = CGPoint(x: 0.7, y: 0.8)
        ember.colors = [CGColor(srgbRed: 0.886, green: 0.467, blue: 0.239, alpha: 0.2), CGColor(srgbRed: 0.886, green: 0.467, blue: 0.239, alpha: 0)]
        ember.opacity = 0
        root.addSublayer(ember)

        layer = root
        wantsLayer = true

        // macOS keeps the saver's process alive after it ends unless the saver leaves by itself.
        DistributedNotificationCenter.default().addObserver(self, selector: #selector(leave), name: Notification.Name("com.apple.screensaver.willstop"), object: nil)
    }

    required init?(coder: NSCoder) { super.init(coder: coder) }

    @objc private func leave() {
        if !isPreview { exit(0) }
    }

    override func startAnimation() {
        super.startAnimation()
        image.add(breathe("transform.scale", from: 1, to: 1.06, over: 120), forKey: "drift")
        ember.add(breathe("opacity", from: 0, to: 1, over: 18), forKey: "glow")
    }

    override func stopAnimation() {
        super.stopAnimation()
        image.removeAllAnimations()
        ember.removeAllAnimations()
    }

    private func breathe(_ path: String, from: Double, to: Double, over seconds: Double) -> CABasicAnimation {
        let move = CABasicAnimation(keyPath: path)
        move.fromValue = from
        move.toValue = to
        move.duration = seconds
        move.autoreverses = true
        move.repeatCount = .infinity
        move.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        return move
    }
}
