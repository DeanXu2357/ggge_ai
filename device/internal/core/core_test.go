package core_test

import (
	"testing"

	"github.com/stretchr/testify/require"

	"github.com/DeanXu2357/ggge_ai/device/internal/core"
)

func TestEndReasonString(t *testing.T) {
	require.Equal(t, "released", core.EndReleased.String())
	require.Equal(t, "forced", core.EndForced.String())
	require.Equal(t, "disconnected", core.EndDisconnected.String())
	require.Equal(t, "overflow", core.EndOverflow.String())
	require.Equal(t, "stopped", core.EndStopped.String())
	require.Equal(t, "unknown", core.EndReason(99).String())
}
