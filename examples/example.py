"""pip install . && SEENLAB_KEY=sl_xxxxxxxxxx python examples/example.py"""

import os

from seenlab import Seenlab

seenlab = Seenlab(os.environ.get("SEENLAB_KEY"), debug=True)
seenlab.signup("example-customer", country="DE")
seenlab.track("example-customer", "example event")
# what is left is sent when Python exits
