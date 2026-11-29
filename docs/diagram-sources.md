# Diagram sources

These Mermaid sources correspond to the static diagrams in the README.

## Architecture

```text
flowchart LR
    Web["React dashboard"] --> API["FastAPI"]
    API --> Queue["Local job queue"]
    CLI["Python commands"] --> Engine["Evaluation and minimization"]
    Queue --> Engine
    Suite["Synthetic chart suite"] --> Engine
    Engine --> Render["PNG renderer and reference answers"]
    Engine <-->|"Chart and question / response"| Provider["Gemma API"]
    Engine --> Evidence["SQLite evidence and local PNG files"]
    Evidence --> API
    Archive["Recorded responses and PNGs"] --> Replay["Offline replay"]
```

## Scoring workflow

```text
flowchart TD
    A["Validate the chart pair"] --> B["Render both charts and compute reference answers"]
    B --> C{"Matching observations in cache?"}
    C -->|"Reuse available slots"| D["Load saved responses"]
    C -->|"Acquire missing or fresh slots"| E["Request responses from Gemma"]
    D --> F["Score each response against its reference answer"]
    E --> F
    F --> G{"All three observations available?"}
    G -->|"No"| H["Inconclusive"]
    G -->|"Yes"| I["Pass, fail, or mixed vote"]
    H --> J["Save evidence for both charts"]
    I --> J
```

## Minimization workflow

```text
flowchart TD
    A["Start with a failing check"] --> B["Remove candidate groups of bars"]
    B --> C{"Is the reduced pair valid?"}
    C -->|"No"| D["Try the next candidate"]
    C -->|"Yes"| E["Evaluate with the same question and failure rule"]
    E --> F{"Does the failure persist?"}
    F -->|"Yes"| G["Keep the smaller candidate"]
    F -->|"No"| D
    D --> H{"Search can continue?"}
    G --> H
    H -->|"Yes"| B
    H -->|"Search complete or budget reached"| I["Acquire fresh confirmation"]
    I --> J{"Failure confirmed?"}
    J -->|"Yes"| K["Save confirmed regression"]
    J -->|"No"| L["Keep candidate as unconfirmed"]
    H -->|"Provider unavailable, cancelled, or timed out"| L
```
