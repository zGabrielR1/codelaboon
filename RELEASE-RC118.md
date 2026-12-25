# Codelaboon 1.0.0rc118

## `codelaboon work` on a new install

Before `codelaboon work init`, the `status`, `start`, `stop` and `logs` actions
printed a Python traceback. They now print the one line saying what to do, and so
do other setup and input errors from `codelaboon work`.
