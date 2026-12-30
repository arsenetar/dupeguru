# Homebrew cask template for dupeGuru.
#
# This file is NOT installable as-is: pkg/update_homebrew.py renders it into
# the final cask by replacing the __VERSION__, __SHA256_ARM64__, and
# __SHA256_X86_64__ tokens with values from the published release assets.
# The cask installs the PyInstaller app bundle produced by the release
# workflow, which must be signed and notarized for Gatekeeper to accept it.
cask "dupeguru" do
  arch arm: "arm64", intel: "x86_64"

  version "__VERSION__"
  sha256 arm:   "__SHA256_ARM64__",
         intel: "__SHA256_X86_64__"

  url "https://github.com/arsenetar/dupeguru/releases/download/#{version}/dupeguru_macOS_Qt_#{arch}_#{version}.zip"
  name "dupeGuru"
  desc "Tool to find duplicate files in a computer system"
  homepage "https://dupeguru.voltaicideas.net/"

  livecheck do
    url :url
    strategy :github_latest
  end

  app "dupeguru.app"

  zap trash: [
    "~/Library/Application Support/dupeGuru",
    "~/Library/Preferences/com.hardcoded-software.dupeguru.plist",
    "~/Library/Saved Application State/com.hardcoded-software.dupeguru.savedState",
  ]
end
