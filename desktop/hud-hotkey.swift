// Global hotkey for the desktop HUD: Control-Option-Command-H runs `hud.sh toggle`.
// Carbon's hotkey API needs no Accessibility permission. Started at login by a LaunchAgent.
// Usage: swiftc -O -o hud-hotkey desktop/hud-hotkey.swift && ./hud-hotkey /path/to/hud.sh
import AppKit
import Carbon.HIToolbox

guard CommandLine.arguments.count == 2 else { print("usage: hud-hotkey /path/to/hud.sh"); exit(2) }
let script = CommandLine.arguments[1]

var pressed = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in
    let toggle = Process()
    toggle.executableURL = URL(fileURLWithPath: "/bin/zsh")
    toggle.arguments = [script, "toggle"]
    try? toggle.run()
    return noErr
}, 1, &pressed, nil, nil)

var hotKey: EventHotKeyRef?
let status = RegisterEventHotKey(UInt32(kVK_ANSI_H), UInt32(controlKey | optionKey | cmdKey),
                                 EventHotKeyID(signature: 0x4852_5448, id: 1),  // "HRTH"
                                 GetApplicationEventTarget(), 0, &hotKey)
guard status == noErr else {
    // Exit 0 so launchd doesn't keep retrying a key combination another app already owns.
    FileHandle.standardError.write(Data("hud-hotkey: couldn't register the hotkey (\(status))\n".utf8))
    exit(0)
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)  // no Dock icon, no menu bar
app.run()
