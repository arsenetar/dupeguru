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

  depends_on "pyqt@5"
  depends_on "python@3.15"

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
    url "https://files.pythonhosted.org/packages/aa/9c/41c11853a5fb67b4639993a628182d326ffe4327eb28a125d202fb49950f/send2trash-2.2.0.tar.gz"
    sha256 "e0ac412073f7984288908d9d8b8d13c82be69a615bb513d948fa2f053447970a"
  end

  resource "xxhash" do
    url "https://files.pythonhosted.org/packages/c9/b5/3d11d3830ace56d67ea83136c24385c3b07da5a9bc62b73b0b94ac096da3/xxhash-4.1.0.tar.gz"
    sha256 "c9b288e4c1f5dae54417bc8a05e6f6daf505783d916b4783f4dd2f2e7d5db486"
  end

  allow_network_access! :build

  def install
    python = "python3.15"
    venv = virtualenv_create(libexec, python)
    venv.pip_install resources

    site_packages = Language::Python.site_packages(python)
    venv_python = venv.root/"bin/python"

    sphinx_site_packages = Language::Python.site_packages(python)
    ENV.prepend_path "PYTHONPATH", Formula["sphinx-doc"].opt_libexec/sphinx_site_packages

    system Formula["pyqt@5"].opt_bin/"pyrcc5", "dupeguru/qt/dg.qrc", out: "dupeguru/qt/dg_rc.py"
    system venv_python, "build.py", "--loc"
    system venv_python, "build.py", "--doc"

    venv.pip_install_and_link(buildpath)

    (libexec/site_packages/"locale").install Dir["build/locale/*"]
    (libexec/site_packages/"help"/"en").install Dir["build/help/en/*"]
  end

  test do
    site_packages = Language::Python.site_packages("python3.15")

    (testpath/"test.py").write <<~PYTHON
      from dupeguru.core import __appname__, __version__
      from dupeguru.qt import dg_rc  # noqa: F401

      assert __appname__ == "dupeGuru"
      assert __version__
    PYTHON
    system libexec/"bin/python", "test.py"

    assert_path_exists libexec/site_packages/"locale/en/LC_MESSAGES/core.mo"
    assert_path_exists libexec/site_packages/"help/en/index.html"
  end
end
