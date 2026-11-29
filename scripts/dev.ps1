$ErrorActionPreference = "Stop"
$ProjectDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$env:PYTHONPATH = Join-Path $ProjectDir "src"
$SampleDir = Join-Path $ProjectDir ".dev\synthetic-library"
$SharedDir = Join-Path $ProjectDir ".dev\shared-data"
python -m personal_file_manager.sample_data $SampleDir
python -m personal_file_manager.main --library $SampleDir --shared-data $SharedDir

