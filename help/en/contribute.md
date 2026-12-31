# Contribute to dupeGuru

dupeGuru is an open-source project maintained by volunteers. Contributions are welcome whether
you write code, report issues, improve documentation, translate the application, test packages, or
help other users.

Normally, this documentation should be enough to get you started, but if it isn't, please open a
discussion at <https://github.com/arsenetar/dupeguru/discussions>. If you are unsure whether an idea
fits the project, asking first is encouraged; it is much easier to coordinate before you spend time
on a large change.

## Development process

- [Source code repository]
- [Issue Tracker]
- [Issue labels meaning]

dupeGuru's source code is on GitHub and thus managed in a Git repository. At all times, you should
be able to build from source a fresh checkout of the `master` branch using instructions from the
`README.md` file at the root of this project. If you can't, it's a bug. Please report it.

`master` is the main development branch, and thus represents what is going to be included in the
next feature release. When needed, we create maintenance branches for bugfixes of the current
feature release.

When implementing a big feature, it's possible that it gets its own branch until
it's stable enough to merge into `master`.

Every release is tagged, the tag name containing the edition (for old versions) and its version.
For example, release 6.6.0 of dupeGuru ME is tagged `me6.6.0`. Newer releases are tagged only
with the version number (because editions don't exist anymore), for example `4.0.0`.

Once you're past building the software, the {doc}`developer documentation </developer/index>` should
be enough to get you started with actual development. Then again, proper documentation is a very
difficult task and, in the case of dupeGuru, this documentation was practically nonexistent until
late in the project, so it's still lacking.

If the documentation does not give you enough information to figure something out, please open an
issue or discussion so the gap can be fixed for the next contributor as well.

## Tasks for non-developers

**Create and comment issues**. The single most useful way for a user who is not a developer to
contribute to a software project is by thoroughly documenting a bug or a feature request. Most of
the time, what we get as developers are emails like "the app crashes" and we spend a lot of time
trying to figure out the cause of that bug. By properly describing the nature and context of a crash
(we learn to do that with experience as a user who reports bugs), you help developers so immensely,
you have no idea.

It's the same thing with feature requests. Description of a feature request, when thoughts have
already been given to how such a feature would fit in the current design, are precious to developers
and help them figure out a clear roadmap for the project.

So, even if you're not a developer, you can always open a GitHub account and create/comment issues.
Your contribution will be much appreciated.

**Documentation**. Most of dupeGuru's user manual is written in Markdown using MyST, while some
developer and API pages still use [reST]. Both formats are built with [Sphinx]. Contributing to the
user manual does not require much more than basic Markdown knowledge.

For a minor documentation correction, open an issue or pull request directly; documentation issues
are relevant to the tracker. For a larger addition, start a discussion first so the scope and
placement can be agreed before you spend time formatting it.

**Translation**. Creating or improving an existing translation is a very good way to contribute to
dupeGuru. For more information about how to do that, see the {doc}`translator guide <translating>`.

[issue labels meaning]: https://github.com/arsenetar/dupeguru/blob/master/CONTRIBUTING.md#issue-and-pull-request-labels
[issue tracker]: https://github.com/arsenetar/dupeguru/issues
[rest]: http://en.wikipedia.org/wiki/ReStructuredText
[source code repository]: https://github.com/arsenetar/dupeguru
[sphinx]: http://sphinx-doc.org/
