from pythonforandroid.recipe import PyProjectRecipe


class PyYAMLRecipe(PyProjectRecipe):
    """PyYAML rein in Python bauen.

    Ohne Recipe packt pip das manylinux-x86_64-Wheel ein (yaml/_yaml.so
    als EM_X86_64 in der arm64-APK). Aus dem Sdist gebaut faellt die
    optionale LibYAML-Erweiterung weg, wenn sie nicht linkbar ist, und
    yaml laeuft mit dem reinen Python-Parser.
    """

    version = "6.0.2"
    url = "https://files.pythonhosted.org/packages/source/P/PyYAML/PyYAML-{version}.tar.gz"
    name = "pyyaml"
    site_packages_name = "yaml"
    depends = ["python3", "setuptools"]


recipe = PyYAMLRecipe()
