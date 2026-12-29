# Codelaboon 1.0.0-rc.161

The first download since rc.158. It carries everything in rc.159 and rc.160, whose
release builds failed, so neither was published.

- **Agents that work together** (rc.159): agents can see, read, call and stop one
  another across projects. Apps outside Codelaboon get the same tools with
  `codelaboon agent connect`.
- **Fixes to those tools** (rc.160): long calls no longer queue the others, run state
  is saved reliably, and web chat shows which agent was asked to do what.
- **Release build**: the source package had grown past its 1 MiB limit. It no longer
  includes the tests and release notes, which stay in the repository. What
  `pip install` puts on your computer is unchanged.
