# Seenlab for Python

See the path to money in your product: who signs up, starts a trial and pays. No dependencies, Python 3.8 and later.

This is for your server. For your website use [seenlab-js](https://github.com/MrEldin/seenlab-js), for apps see [all libraries](#all-seenlab-libraries).

## Install

```sh
pip install git+https://github.com/MrEldin/seenlab-python
```

## Start

```python
import os
from seenlab import Seenlab

seenlab = Seenlab(os.environ.get("SEENLAB_KEY"))
```

Your key starts with `sl_`. Copy it in [Seenlab](https://seenlab.io): **Money → Connect**. It is public, so it may be in your code.

Make one client when your app starts and use it everywhere:

<details><summary><b>Django</b></summary>

```python
# yourproject/analytics.py
from django.conf import settings
from seenlab import Seenlab

seenlab = Seenlab(settings.SEENLAB_KEY)
```

```python
# in any view or signal
from yourproject.analytics import seenlab

seenlab.signup(user.pk)
```

</details>
<details><summary><b>Flask</b></summary>

```python
app = Flask(__name__)
seenlab = Seenlab(os.environ.get("SEENLAB_KEY"))

@app.post("/join")
def join():
    user = create_user(request.form)
    seenlab.signup(user.id)
    return redirect("/welcome")
```

</details>
<details><summary><b>FastAPI</b></summary>

```python
app = FastAPI()
seenlab = Seenlab(os.environ.get("SEENLAB_KEY"))

@app.post("/join")
async def join(form: JoinForm):
    user = await create_user(form)
    seenlab.signup(user.id)  # returns at once, no await needed
    return {"ok": True}
```

</details>

## That's it. This now works by itself

- Every call returns at once. Events are sent in the background, together.
- When Seenlab cannot be reached, events wait and are tried again.
- When your program ends, what is left is sent first.
- Nothing here ever raises into your code.

## Tell us what happens

One line where it happens:

```python
seenlab.signup(user.id)
seenlab.trial(user.id)
seenlab.purchase(user.id, 49, "USD", "inv_123")
seenlab.track(user.id, "report exported")
```

Every call takes `country="DE"`, if you know it.

Do you use Stripe or Paddle? Connect them in Seenlab (**Money → Connect**) and leave out `purchase`.

## All calls

| Call | When |
| --- | --- |
| `Seenlab(key)` | Once. Options: `debug=True`. |
| `signup(customer_id)` | The customer made an account. |
| `paywall(customer_id)` | The customer saw your prices. |
| `trial(customer_id)` | The customer started a free trial. |
| `purchase(customer_id, 49, "USD", "id")` | The customer paid. With an id the same payment never counts twice. |
| `track(customer_id, "name")` | Anything else. |
| `flush()` | Send now and wait for it. Only needed in AWS Lambda and the like. |
| `close()` | Send what is left and stop. Runs by itself when Python exits. |

The customer id is your own id for the person, always the same one. Names have at most 40 characters: a-z, 0-9, `_`, `.`, `-` and spaces. Capital letters become small ones.

## See that it works

```python
seenlab = Seenlab(key, debug=True)
```

Look at your program's error output.

You see one line for everything that is sent, with the server's answer:

```
[Seenlab] sent signup → 200, counted 1 of 1
```

The event shows in Seenlab a few seconds later. "counted 0" after a purchase means it was already counted.

## What is sent, and what never is

**Sent:** your id for the customer, the event's name and time, the country if you pass it, and for a purchase the amount, currency and transaction id.

**Ids:** an id of 8 to 64 letters, digits and dashes (like a UUID) is sent as it is. Any other id, such as `42` or an email, is turned into a SHA-256 hash first. A number or an email can be guessed back from its hash, so a random id is the better choice.

**Never sent:** names, emails, cookies, IP addresses of your customers, or anything else about them.

## Questions

**Does it slow my requests down?**<br>
No. A call only puts the event into a list. A background thread sends it.

**What happens when Seenlab cannot be reached?**<br>
Events wait in memory (up to 1,000) and are tried again, first after 5 seconds, then less and less often.

**Are events lost when my program stops?**<br>
No. What is left is sent when the program ends, for at most 3 seconds. Only a crash or a hard kill loses it.

**What about tests?**<br>
A client without a key does nothing. So leave `SEENLAB_KEY` empty in tests and there is nothing to mock.

**What if I send something twice?**<br>
Sign-up, paywall and trial count once per customer, and a purchase counts once per transaction id. Your own events count every time.

**I use Stripe or Paddle. Do I need `purchase`?**<br>
No. Connect them in Seenlab (**Money → Connect**) and payments are read from there.

**I also use Seenlab on my website. Where do I call `signup`?**<br>
In one place only, the website or the server. They know the person under different ids, so calling both counts two sign-ups.

**GDPR?**<br>
You decide what to send: skip the calls for customers who said no.

**Gunicorn, uWSGI, Celery?**<br>
They work, also when the client was made before the workers were forked. uWSGI needs `enable-threads = true`.

**Which licence?**<br>
[MIT](LICENSE). Use it anywhere.

## All Seenlab libraries

[iOS](https://github.com/MrEldin/seenlab-swift) · [Android](https://github.com/MrEldin/seenlab-android) · [React Native and Expo](https://github.com/MrEldin/seenlab-react-native) · [Flutter](https://github.com/MrEldin/seenlab-flutter) · [Web and Node](https://github.com/MrEldin/seenlab-js) · [Python](https://github.com/MrEldin/seenlab-python) · [PHP and Laravel](https://github.com/MrEldin/seenlab-php) · [Ruby](https://github.com/MrEldin/seenlab-ruby) · [Go](https://github.com/MrEldin/seenlab-go) · [.NET and Unity](https://github.com/MrEldin/seenlab-dotnet) · [Java](https://github.com/MrEldin/seenlab-java) · [Rust](https://github.com/MrEldin/seenlab-rust)
