# Codelaboon 1.0.0rc112

## Browser chat limits

When a chat website answered with its usage-limit notice, Codelaboon passed it
to the engine as the model's reply. It is now an error, the browser model rests
for an hour, and a non-stop mission moves to another model.

The notices are recognised by common opening words. They have not been checked
against each site's real wording, and a limit shown only as a page banner is not
detected.
