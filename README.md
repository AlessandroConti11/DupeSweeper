README


python3 -m babel.messages.frontend extract -F locale/babel.cfg -k N_ --add-comments=TRANSLATORS: --no-location -o locale/dupe_sweeper.pot . && python3 -m babel.messages.frontend update -i locale/dupe_sweeper.pot -d locale -D dupe_sweeper --ignore-obsolete && python3 -m babel.messages.frontend compile -d locale -D dupe_sweeper --statistics

modificare il .pot e il .po