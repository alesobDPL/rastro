Output ../check-migrations.gif

Set Shell bash
Set Width 1120
Set Height 600
Set FontSize 18
Set Theme "Dracula"
Set Padding 16
Set Framerate 12
Set TypingSpeed 15ms

Hide
Type "export PS1='$ '"
Enter
Type "clear"
Enter
Sleep 500ms
Show

Type "cat migrations/001_clinica.sql"
Enter
Sleep 3s

Type "rastro check-migrations migrations/001_clinica.sql --no-config -o resultado.json --markdown informe.md"
Enter
Sleep 1s
Type 'echo "salida: $?"'
Enter
Sleep 3s

Type "rastro check-migrations migrations/001_clinica.sql --no-config -o resultado.json --markdown informe.md --fail-on sensitive"
Enter
Sleep 1s
Type 'echo "salida: $?"'
Enter
Sleep 3s

Type "cat rastro.yml"
Enter
Sleep 3s

Type "rastro check-migrations migrations/001_clinica.sql -o resultado.json --markdown informe.md --fail-on sensitive"
Enter
Sleep 1s
Type 'echo "salida: $?"'
Enter
Sleep 3s

Hide
Type "rm -f resultado.json informe.md"
Enter
Sleep 500ms
Show
