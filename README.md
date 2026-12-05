# URL Shortener

A URL shortening service with short-to-long URL redirection, Base62-encoded short codes planned around 10 years of storage, and Docker-based configuration.
It aims to scale to 100 million writes per day, with a worker queue for non-critical tasks such as click analytics and a rate limiter to prevent API abuse.
**Status:** early development; most of these features are planned and being actively built.