<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api, ApiError } from '@/lib/api'
import type { Device } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import Badge from '@/components/ui/Badge.vue'
import Tabs from '@/components/ui/Tabs.vue'
import TabsList from '@/components/ui/TabsList.vue'
import TabsTrigger from '@/components/ui/TabsTrigger.vue'
import TabsContent from '@/components/ui/TabsContent.vue'
import ActiveAlarmsPanel from '@/components/device/ActiveAlarmsPanel.vue'
import CommandsPanel from '@/components/device/CommandsPanel.vue'
import ConfigPanel from '@/components/device/ConfigPanel.vue'
import EventsPanel from '@/components/device/EventsPanel.vue'
import OverviewPanel from '@/components/device/OverviewPanel.vue'
import TelemetryPanel from '@/components/device/TelemetryPanel.vue'
import FaultsAlarmsPanel from '@/components/device/FaultsAlarmsPanel.vue'
import LogsPanel from '@/components/device/LogsPanel.vue'
import OperationsPanel from '@/components/device/OperationsPanel.vue'

const props = defineProps<{ id: string }>()

const device = ref<Device | null>(null)
const loading = ref(true)
const error = ref('')

usePolling(async () => {
  try {
    device.value = await api.devices.get(props.id)
    error.value = ''
  } catch (e) {
    // Keep what is on screen through a passing failure.
    if (!device.value || (e instanceof ApiError && e.status === 404)) {
      device.value = null
      error.value =
        e instanceof ApiError && e.status === 404 ? 'Device not found.' : 'Could not load the device.'
    }
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div>
    <RouterLink to="/" class="text-sm text-muted-foreground hover:text-foreground">&larr; Devices</RouterLink>

    <div v-if="loading" class="mt-4 text-sm text-muted-foreground">Loading…</div>
    <div v-else-if="error" class="mt-4 text-sm text-danger">{{ error }}</div>
    <template v-else-if="device">
      <div class="mt-2 mb-6 flex items-center gap-3">
        <h1 class="text-xl font-semibold">{{ device.name }}</h1>
        <Badge :tone="device.online ? 'success' : 'neutral'">{{ device.online ? 'Online' : 'Offline' }}</Badge>
        <Badge :tone="device.pairing_state === 'authorized' ? 'accent' : 'neutral'">{{
          device.pairing_state
        }}</Badge>
      </div>

      <Tabs default-value="overview">
        <TabsList>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="telemetry">Telemetry</TabsTrigger>
          <TabsTrigger value="faults">Faults &amp; Alarms</TabsTrigger>
          <TabsTrigger value="events">Events</TabsTrigger>
          <TabsTrigger value="logs">Logs</TabsTrigger>
          <TabsTrigger value="config">Configuration</TabsTrigger>
          <TabsTrigger value="commands">Commands</TabsTrigger>
          <TabsTrigger value="ops">Operations</TabsTrigger>
        </TabsList>

        <TabsContent value="overview">
          <OverviewPanel :device="device" @updated="device = $event" />
        </TabsContent>

        <TabsContent value="telemetry">
          <TelemetryPanel :device-id="device.id" />
        </TabsContent>
        <TabsContent value="faults">
          <ActiveAlarmsPanel :device-id="device.id" class="mb-6" />
          <FaultsAlarmsPanel :device-id="device.id" />
        </TabsContent>
        <TabsContent value="logs">
          <LogsPanel :device-id="device.id" />
        </TabsContent>
        <TabsContent value="events">
          <EventsPanel :device-id="device.id" />
        </TabsContent>
        <TabsContent value="config">
          <ConfigPanel :device="device" />
        </TabsContent>
        <TabsContent value="commands">
          <CommandsPanel :device-id="device.id" />
        </TabsContent>
        <TabsContent value="ops">
          <OperationsPanel :device="device" @updated="device = $event" />
        </TabsContent>
      </Tabs>
    </template>
  </div>
</template>
