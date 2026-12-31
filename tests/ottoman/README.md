# Ottoman Turkish passage fixtures

The eight passages in `passages.json` contain the original-script `text_arabic` fields for 24 sentences from the OTA-BOUN Ottoman Turkish dependency treebank. The treebank draws on literary and nonfiction works published between 1900 and 1928. The sentence IDs identify the exact records in the pinned training and test files. [Source revision](https://github.com/UniversalDependencies/UD_Ottoman_Turkish-BOUN/tree/f4eeda591a73148b57b48edc68e775b866701729)

Şaziye Betül Özateş, Tarık Emre Tıraş, Efe Eren Genç and Esma Fatıma Bilgin Taşdemir created the treebank. Its text and this fixture adaptation are licensed under Creative Commons Attribution-ShareAlike 4.0 International. [Treebank paper](https://aclanthology.org/2024.law-1.18/) · [License](https://creativecommons.org/licenses/by-sa/4.0/)

Each passage joins three consecutive source sentences with a single ASCII space. The passage boundaries are editorial. Spelling, combining marks, join controls, punctuation, digits and whitespace inside each source sentence are preserved. The three `nut_mk` passages contain embedded numbers. The other five passages sample different works and include vocalization and dialogue punctuation.
