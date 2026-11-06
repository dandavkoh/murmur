# Builds an 8-speaker German test meeting (meeting8.ogg + truth.txt next to this script)
# from 3 Windows OneCore voices + ffmpeg pitch shifts. Run with Windows PowerShell 5.1 (WinRT):
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File asr/spike/tts8.ps1
$ErrorActionPreference = 'Stop'
$out = $PSScriptRoot
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.SpeechSynthesis.SpeechSynthesizer, Windows.Media.SpeechSynthesis, ContentType = WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }

$synth = New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
$voices = @{}; foreach ($v in [Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices) { $voices[$v.DisplayName.Split(' ')[1]] = $v }

# speaker -> voice, pitch factor (asetrate)
$spk = [ordered]@{
  A = @('Hedda', 1.00); B = @('Stefan', 1.00); C = @('Katja', 1.00); D = @('Stefan', 0.84)
  E = @('Hedda', 0.86); F = @('Katja', 1.16); G = @('Stefan', 1.18); H = @('Hedda', 1.14)
}
$lines = @(
 'A|Guten Morgen zusammen. Heute geht es um den Umzug des Lagers nach Halle drei und um das Budget fuer das naechste Quartal.',
 'B|Danke. Ich fange mit dem Stand der Logistik an. Die Regale sind bestellt, Lieferung ist fuer die Kalenderwoche zwoelf zugesagt.',
 'C|Wichtig ist mir, dass die Kommissionierung waehrend des Umzugs nicht stillsteht. Wir haben im Maerz viele Auftraege.',
 'D|Aus Sicht der Haustechnik brauchen wir vorher neue Steckdosen und eine Pruefung der Sprinkleranlage in Halle drei.',
 'E|Die Pruefung kann ich beauftragen. Der Pruefer hat Ende Februar noch Termine frei.',
 'F|Was kostet das alles zusammen? Im Budget stehen fuer den Umzug bisher nur achtzigtausend Euro.',
 'G|Die Regale allein kosten zweiundfuenfzigtausend. Mit Elektrik und Pruefung landen wir eher bei fuenfundneunzigtausend.',
 'H|Dann muessen wir entweder umschichten oder den Umzug in zwei Etappen machen. Ich waere fuer zwei Etappen.',
 'A|Gut, halten wir fest: Zwei Etappen. Die erste Etappe betrifft nur das Kleinteilelager.',
 'C|Einverstanden, wenn die Kommissionierung fuer Kleinteile maximal zwei Tage unterbrochen wird.',
 'B|Zwei Tage schaffen wir, wenn wir am Wochenende umziehen. Ich plane das mit dem Team.',
 'D|Fuer die Elektrik brauche ich bis Freitag eine Zeichnung, wo genau die Arbeitsplaetze hinkommen.',
 'H|Die Zeichnung schicke ich dir bis Donnerstag.',
 'F|Und wer klaert die Mehrkosten mit der Geschaeftsfuehrung?',
 'G|Das mache ich. Ich bereite eine Aufstellung vor und stelle sie naechsten Dienstag vor.',
 'E|Offen ist noch, ob die Versicherung den Umzug abdeckt. Das sollten wir nicht vergessen.',
 'A|Richtig. Das nehme ich mit. Gibt es sonst noch etwas?',
 'B|Nur eine Kleinigkeit: Wir brauchen fuer das Wochenende zwei zusaetzliche Stapler, die miete ich an.',
 'C|Dann bitte auch an die Schulung fuer die Aushilfen denken.',
 'H|Die Schulung kann ich am Freitagnachmittag machen.',
 'A|Prima. Dann danke ich allen. Wir sehen uns naechste Woche wieder.'
)

$i = 0; $parts = @(); $truth = @()
foreach ($l in $lines) {
  $s, $text = $l.Split('|', 2); $v = $spk[$s]
  $synth.Voice = $voices[$v[0]]
  $stream = Await ($synth.SynthesizeTextToStreamAsync($text)) ([Windows.Media.SpeechSynthesis.SpeechSynthesisStream])
  $raw = Join-Path $out ("raw{0:d2}.wav" -f $i)
  $fs = [IO.File]::Create($raw); [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream).CopyTo($fs); $fs.Close()
  $seg = Join-Path $out ("seg{0:d2}.wav" -f $i)
  $p = [double]$v[1]
  $af = "aresample=16000,asetrate=$([int](16000*$p)),aresample=16000,atempo=$([math]::Round(1/$p,4)),apad=pad_dur=0.6"
  ffmpeg -loglevel error -y -i $raw -af $af -ac 1 -ar 16000 $seg
  $parts += "file '$seg'"; $truth += "$s $text"; $i++
}
$parts | Set-Content -Encoding ascii (Join-Path $out 'list.txt')
$truth | Set-Content -Encoding utf8 (Join-Path $out 'truth.txt')
ffmpeg -loglevel error -y -f concat -safe 0 -i (Join-Path $out 'list.txt') -c:a libopus -b:a 32k (Join-Path $out 'meeting8.ogg')
Remove-Item (Join-Path $out 'raw*.wav'), (Join-Path $out 'seg*.wav')
Write-Output "ok"
