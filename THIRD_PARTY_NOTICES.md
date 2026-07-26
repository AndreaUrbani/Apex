# Third-party notices

Apex Live is an unofficial fan project. The MIT License in `LICENSE` applies
only to the original Apex Live source code and synthetic demo content. It does
not grant rights to Formula 1 timing data, race data, audio, trademarks, or
other third-party material.

## Formula 1 live data and marks

Apex Live can connect, at the user's request, to a public Formula 1 live timing
service. Live timing packets and Team Radio media are fetched at runtime and
are not included in this repository. Locally generated recordings,
diagnostics, databases, and downloaded media are excluded from version
control.

Formula 1's legal notices state that live timing data, historical race data,
results, audio-visual material, names, and related marks are protected, and
describe their material as intended for personal, non-commercial use unless
otherwise permitted.

Users are responsible for reviewing and complying with the current Formula 1
terms before enabling the live connector:

- <https://www.formula1.com/en/information/legal-notices.7egvZU48hzrypubGBNcQKt>

Formula 1, F1, FORMULA ONE, FIA FORMULA ONE WORLD CHAMPIONSHIP, GRAND PRIX, and
related marks belong to their respective owners. No affiliation, endorsement,
or official status is claimed.

## Jolpica F1 historical data

The optional historical database is downloaded and generated on the user's
machine from the Jolpica F1 database dump. The generated SQLite database is not
distributed with Apex Live.

Jolpica F1 publishes its software under Apache-2.0, while its API terms state
that the data is licensed under Creative Commons
Attribution-NonCommercial-ShareAlike 4.0 International
(`CC BY-NC-SA 4.0`). Uses of that data and adaptations must follow the current
Jolpica terms, including attribution, non-commercial use, and share-alike
requirements where applicable.

- Project: <https://github.com/jolpica/jolpica-f1>
- Terms: <https://github.com/jolpica/jolpica-f1/blob/main/TERMS.md>
- Data license: <https://creativecommons.org/licenses/by-nc-sa/4.0/>

Suggested attribution:

```text
Historical Formula 1 data provided by the Jolpica F1 project under
CC BY-NC-SA 4.0.
```

## Circuit geometry

The circuit geometry catalog is sourced from
[`bacinger/f1-circuits`](https://github.com/bacinger/f1-circuits), distributed
under the MIT License.

Copyright © 2019–2025 Tomislav Bacinger.

The complete attribution included with the data is available in
[`data/CIRCUIT_DATA_LICENSE.md`](data/CIRCUIT_DATA_LICENSE.md).

## No transfer of third-party rights

The Apex Live MIT License does not replace or override any third-party terms.
Downloading this repository gives users permission to use the original Apex
Live code under MIT; it does not grant a license to redistribute live timing
captures, Team Radio files, official imagery, logos, or generated third-party
databases.

