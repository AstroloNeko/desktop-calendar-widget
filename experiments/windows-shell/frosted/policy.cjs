function supports(platform,release,theme) {
  return platform==='win32' && Number(release.split('.')[2])>=22621 &&
    !theme.shouldUseHighContrastColors && !theme.prefersReducedTransparency
}

// A successful DWM read is necessary but cannot prove visible composition.
function accepted(state) {
  return state?.hr===0 && state.backdrop===3
}
module.exports={supports,accepted}
