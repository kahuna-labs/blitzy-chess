# Polyglot opening book source

`polyglot-opening-book.bin` is generated from the main lines in `2moves_v2.pgn` from [official-stockfish/books](https://github.com/official-stockfish/books), commit `37751b08db745aa02babfa74056dd1168b9da803` (CC0 1.0). Each position and move is encoded as a standard Polyglot entry with unit weight.

During integration, the 24 valid Polyglot records from the incoming master version were retained alongside these generated records. The source provenance and weights for those additional records were not recorded in that branch. All records are sorted by Polyglot position key in the merged file.
