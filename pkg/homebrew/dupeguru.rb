# Homebrew formula template for dupeGuru.
#
# This file is NOT installable as-is: pkg/update_homebrew.py renders it into
# the final formula by replacing the __TARBALL_URL__, __TARBALL_SHA256__, and
# __RESOURCES__ tokens. CI renders it against a checkout tarball to test, and
# the release workflow renders it against the published tag tarball for
# distribution. Edit the static parts freely; never commit rendered output.
class Dupeguru < Formula
  include Language::Python::Virtualenv

  desc "Tool to find duplicate files in a computer system"
  homepage "https://dupeguru.voltaicideas.net/"
  url "__TARBALL_URL__"
  sha256 "__TARBALL_SHA256__"
  license "GPL-3.0-only"
  head "https://github.com/arsenetar/dupeguru.git", branch: "master"

  livecheck do
    url :stable
    strategy :github_latest
  end

  depends_on "sphinx-doc" => :build

  depends_on "pyqt@5"
  depends_on "python@3.15"

__RESOURCES__

  allow_network_access! :build

  def install
    python = "python3.15"
    venv = virtualenv_create(libexec, python)
    venv.pip_install resources

    site_packages = Language::Python.site_packages(python)
    venv_python = venv.root/"bin/python"

    sphinx_site_packages = Language::Python.site_packages(python)
    ENV.prepend_path "PYTHONPATH", Formula["sphinx-doc"].opt_libexec/sphinx_site_packages

    system Formula["pyqt@5"].opt_bin/"pyrcc5", "dupeguru/qt/dg.qrc", "-o", "dupeguru/qt/dg_rc.py"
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
