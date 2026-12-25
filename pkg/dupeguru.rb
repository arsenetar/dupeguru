class Dupeguru < Formula
  include Language::Python::Virtualenv

  desc "Tool to find duplicate files in a computer system"
  homepage "https://dupeguru.voltaicideas.net/"
  url "https://github.com/arsenetar/dupeguru/archive/refs/tags/4.4.0.tar.gz"
  # Update this checksum with the published 4.4.0 source tarball checksum.
  sha256 "UPDATE_WITH_4.4.0_SOURCE_TARBALL_SHA256"
  license "GPL-3.0-only"
  head "https://github.com/arsenetar/dupeguru.git", branch: "master"

  livecheck do
    url :stable
    strategy :github_latest
  end

  depends_on "sphinx-doc" => :build

  depends_on "pillow"
  depends_on "pyqt"
  depends_on "python@3.15"
  depends_on "qtbase"

  pypi_packages package_name:     "",
                extra_packages:   %w[distro mutagen polib semantic-version send2trash xxhash]

  resource "distro" do
    url "https://files.pythonhosted.org/packages/fc/f8/98eea607f65de6527f8a2e8885fc8015d3e6f5775df186e443e0964a11c3/distro-1.9.0.tar.gz"
    sha256 "2fa77c6fd8940f116ee1d6b94a2f90b13b5ea8d019b98bc8bafdcabcdd9bdbed"
  end

  resource "mutagen" do
    url "https://files.pythonhosted.org/packages/df/70/1675da133ea92227da41bf5b24e1c66be597ff736a1533ade41da986852f/mutagen-1.48.1.tar.gz"
    sha256 "8f95637ab9f6f305cec6bd1294e197debe207998e3e068596563c74f86b0a173"
  end

  resource "polib" do
    url "https://files.pythonhosted.org/packages/10/9a/79b1067d27e38ddf84fe7da6ec516f1743f31f752c6122193e7bce38bdbf/polib-1.2.0.tar.gz"
    sha256 "f3ef94aefed6e183e342a8a269ae1fc4742ba193186ad76f175938621dbfc26b"
  end

  resource "semantic-version" do
    url "https://files.pythonhosted.org/packages/7d/31/f2289ce78b9b473d582568c234e104d2a342fd658cc288a7553d83bb8595/semantic_version-2.10.0.tar.gz"
    sha256 "bdabb6d336998cbb378d4b9db3a4b56a1e3235701dc05ea2690d9a997ed5041c"
  end

  resource "send2trash" do
    url "https://files.pythonhosted.org/packages/fd/3a/aec9b02217bb79b87bbc1a21bc6abc51e3d5dcf65c30487ac96c0908c722/Send2Trash-1.8.3.tar.gz"
    sha256 "b18e7a3966d99871aefeb00cfbcfdced55ce4871194810fc71f4aa484b953abf"
  end

  resource "xxhash" do
    url "https://files.pythonhosted.org/packages/0d/31/57c33f9d0755882926e1454ad09bb3d808270f746fbb1c10fecd50415d02/xxhash-3.8.2.tar.gz"
    sha256 "2506a631a506c01db09d6eae288d731a0ba4f58a9e7a8c805dca08c61a9267a4"
  end

  allow_network_access! :build

  def install
    python = "python3.15"
    venv = virtualenv_create(libexec, python)
    venv.pip_install resources

    site_packages = Language::Python.site_packages(python)
    venv_python = venv.root/"bin/python"

    rcc = Formula["qtbase"].opt_bin/"rcc"
    rcc = Formula["qtbase"].opt_libexec/"rcc" unless rcc.exist?
    ENV["RCC"] = rcc

    sphinx_site_packages = Language::Python.site_packages(python)
    ENV.prepend_path "PYTHONPATH", Formula["sphinx-doc"].opt_libexec/sphinx_site_packages

    system venv_python, "-c", <<~PYTHON
      from hscommon.build import build_qt_resources

      build_qt_resources("qt/dg.qrc", "qt/dg_rc.py")
    PYTHON
    system venv_python, "build.py", "--loc"
    system venv_python, "build.py", "--doc"

    venv.pip_install_and_link(buildpath)

    (libexec/site_packages/"locale").install Dir["build/locale/*"]
    (libexec/site_packages/"help"/"en").install Dir["build/help/en/*"]
  end

  test do
    site_packages = Language::Python.site_packages("python3.15")
    assert_match version.to_s, shell_output("#{bin}/dupeguru --version")

    (testpath/"test.py").write <<~PYTHON
      from pathlib import Path

      from PIL import Image

      from core.pe import image
      from qt import dg_rc  # noqa: F401

      path = Path("test.png")
      Image.new("RGB", (32, 32), "red").save(path)
      assert len(image.get_blocks(path, 15)) == 225
    PYTHON
    system libexec/"bin/python", "test.py"

    assert_path_exists libexec/site_packages/"locale/en/LC_MESSAGES/core.mo"
    assert_path_exists libexec/site_packages/"help/en/index.html"
  end
end
