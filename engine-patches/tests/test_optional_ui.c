#include <stdbool.h>
#include <stddef.h>
#include <strings.h>
#include <assert.h>
#include <stdio.h>
#include "renderer/r_optional_ui.h"
int main(void) {
    assert(R_IsOptionalUiOverlay("UI\\Console\\Orc\\OrcUITile05Overlay"));
    assert(R_IsOptionalUiOverlay("ui/console/Orc/orcUiTile06Overlay.DDS"));
    assert(R_IsOptionalUiOverlay("UI\\Console\\Human\\HumanUITile05Overlay.blp"));
    assert(R_IsOptionalUiOverlay("ui/console/nightelf/nightelfuitile06overlay"));
    assert(R_IsOptionalUiOverlay("ui/console/undead/undeaduitile05overlay"));
    assert(R_IsOptionalUiOverlay("UI\\Widgets\\EscMenu\\Default\\cinematic-panel-background.blp"));
    assert(!R_IsOptionalUiOverlay("ui/console/orc/orcuitile05overlax"));
    assert(!R_IsOptionalUiOverlay("ui/console/orc/orcuitile05overlay.bad"));
    assert(!R_IsOptionalUiOverlay("ui/console/orc/orcuitile05"));
    assert(!R_IsOptionalUiOverlay("ui/console/orc/orcuitile05overlay/evil"));
    assert(!R_IsOptionalUiOverlay("UI\\Widgets\\HeavyBorderBackGround.blp"));
    assert(!R_IsOptionalUiOverlay("UI\\Widgets\\EscMenu\\Default\\cinematic-panel-background.blp.bak"));
    assert(!R_IsOptionalUiOverlay(NULL));
    puts("PASS exact missing optional console overlay classifier");
}
