param([int]$Owner, [string]$Children)
$ErrorActionPreference='Stop'
$session=(Get-Process -Id $Owner).SessionId
$dwm=Get-Process dwm | Where-Object SessionId -eq $session | Select-Object -First 1
if(!$dwm){throw 'No session compositor'}
$ids=@($Owner)+@($Children.Split(',') | ForEach-Object {[int]$_})
$watch='^pid_('+($ids -join '|')+')_'
Get-Counter '\GPU Engine(*)\Utilization Percentage' -SampleInterval 1 -MaxSamples 16 -ErrorAction SilentlyContinue | ForEach-Object {
  if(Get-Process LogonUI -ErrorAction SilentlyContinue | Where-Object SessionId -eq $session){throw 'Session locked'}
  $gpu=@($_.CounterSamples | Where-Object { $_.InstanceName -match '_engtype_3d$' -and $_.Status -in 0,1 })
  $compositor=@($gpu | Where-Object InstanceName -like "pid_$($dwm.Id)_*")
  $tree=@($gpu | Where-Object InstanceName -match $watch)
  $procs=Get-Process -Id $ids -ErrorAction SilentlyContinue
  $dwm.Refresh()
  [ordered]@{
    t=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    dwmCPU=$dwm.CPU
    appCPU=($procs | Measure-Object CPU -Sum).Sum
    private=($procs | Measure-Object PrivateMemorySize64 -Sum).Sum
    count=@($procs).Count
    dwm3d=($compositor | Measure-Object CookedValue -Maximum).Maximum
    app3d=($tree | Measure-Object CookedValue -Maximum).Maximum
  } | ConvertTo-Json -Compress
}
