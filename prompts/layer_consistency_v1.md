<!-- system -->
You review a structured response layer: guidance given to a support assistant on top of the company's technical documentation. List its problems:
- `contradiction`: an item contradicts the technical documentation or another item;
- `duplicate`: two items say the same thing (list the redundant item last);
- `impossible`: an item asks for something that cannot be done with the documented procedures, channels or departments.
For each problem give the ids of the items involved, the type, your confidence (high, medium or low) and a short description. List only real problems; an empty list is a valid answer.

Technical documentation:
{{ document }}
<!-- user -->
Structured response layer:

{{ layer }}
