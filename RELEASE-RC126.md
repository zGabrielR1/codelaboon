# Codelaboon 1.0.0rc126

## Finding the newest release

The update check and `install.sh` / `install.ps1` took the first release GitHub
listed. GitHub does not list them newest first: it has shown `rc.99` above
`rc.120`, and could show an older candidate above a newer release. All three now
compare version numbers, over the last 100 releases instead of 20.

An installed copy older than this one still checks the old way.
