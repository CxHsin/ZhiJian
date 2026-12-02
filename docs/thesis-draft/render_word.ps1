param([string]$InputDoc,[string]$OutputPdf,[switch]$Refresh)
$ErrorActionPreference='Stop'
$word=New-Object -ComObject Word.Application
$word.Visible=$false
$word.DisplayAlerts=0
try {
  $doc=$word.Documents.Open($InputDoc,$false,(!$Refresh.IsPresent))
  if ($Refresh) {
    $doc.Fields.Update() | Out-Null
    foreach($toc in $doc.TablesOfContents){$toc.Update()}
    foreach($pair in @(@(-20,14,1,0),@(-21,12,0,24))) {
      $style=$doc.Styles.Item($pair[0])
      $style.Font.NameFarEast='宋体'
      $style.Font.Name='Times New Roman'
      $style.Font.Size=$pair[1]
      $style.Font.Bold=$pair[2]
      $style.ParagraphFormat.Alignment=0
      $style.ParagraphFormat.LeftIndent=$pair[3]
      $style.ParagraphFormat.FirstLineIndent=0
      $style.ParagraphFormat.SpaceBefore=0
      $style.ParagraphFormat.SpaceAfter=0
      $style.ParagraphFormat.LineSpacingRule=5
      $style.ParagraphFormat.LineSpacing=15
    }
    foreach($toc in $doc.TablesOfContents){$toc.UpdatePageNumbers()}
    $doc.Save()
  }
  $doc.ExportAsFixedFormat($OutputPdf,17)
  $pages=$doc.ComputeStatistics(2)
  $doc.Close(0)
  Write-Output "Rendered $pages pages: $OutputPdf"
} finally {$word.Quit(); [Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null}
