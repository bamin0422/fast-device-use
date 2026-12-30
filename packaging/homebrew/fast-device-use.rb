class FastDeviceUse < Formula
  desc "Operate other phones, tablets and computers fast (CLI, HTTP and MCP server)"
  homepage "https://github.com/bamin0422/fast-device-use"
  version "0.1.2"
  license "MIT"

  bottle do
    root_url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.2"
    sha256 cellar: :any_skip_relocation, arm64_sequoia: "d1788801e38b543d5d60da98b61f0ebce761989405463e8146346924827b66c5"
    sha256 cellar: :any_skip_relocation, sequoia: "05a378efa4e3b27e5cc62d4404397df62c5da849974c2e7eee046c0a295efb99"
    sha256 cellar: :any_skip_relocation, x86_64_linux: "acdf5856e207406b28b2ea05fb072d99c8a203b0ad116ad03a1db679d9c1759c"
  end

  # native/bin 의 스트림·커서 도우미가 macOS 15.0 이상용으로 빌드된다.
  depends_on macos: :sequoia

  on_macos do
    on_arm do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.2/fast-device-use-macos-arm64.tar.gz"
      sha256 "611c24270d61ffc0684c37a7da60b7d1b4b9c69466d71d436fb51fc4c2c3ec18"
    end
    on_intel do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.2/fast-device-use-macos-x64.tar.gz"
      sha256 "8c006dfa732c651669c9f9a77983a3b06d6f641393e4ec8b462b2e8ae48c7159"
    end
  end

  on_linux do
    on_intel do
      url "https://github.com/bamin0422/fast-device-use/releases/download/v0.1.2/fast-device-use-linux-x64.tar.gz"
      sha256 "4da10cee2d3a4c200531d12b589073e5b002324543ab36b9bba56ab46d3c4932"
    end
  end

  def install
    libexec.install Dir["*"]
    bin.install_symlink libexec/"fast-device-use"
  end

  def caveats
    <<~EOS
      On macOS, allow Screen Recording and Accessibility for your terminal on first run.
    EOS
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/fast-device-use --version")
  end
end
