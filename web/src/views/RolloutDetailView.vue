<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { api, ApiError } from '@/lib/api'
import { formatTime, statusTone, words } from '@/lib/format'
import { deviceTotal, stageLabel, targetLabel } from '@/lib/rollout'
import type { Rollout, RolloutDevice } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Dialog from '@/components/ui/Dialog.vue'
import Table from '@/components/ui/Table.vue'

const props = defineProps<{ id: string }>()
const auth = useAuthStore()
const rollout = ref<Rollout | null>(null)
const devices = ref<RolloutDevice[]>([])
const deviceCount = ref(0)
const loadError = ref('')
const actionError = ref('')
const busy = ref(false)
const confirming = ref<'start' | 'resume' | 'cancel' | null>(null)

async function load() {
  try {
    const [r, d] = await Promise.all([api.rollouts.get(props.id), api.rollouts.devices(props.id)])
    rollout.value = r
    devices.value = d.items
    deviceCount.value = d.page.total
    loadError.value = ''
  } catch (e) {
    loadError.value =
      e instanceof ApiError && e.status === 404 ? 'Rollout not found.' : 'Could not load the rollout.'
  }
}
usePolling(load)

async function act(action: 'start' | 'pause' | 'resume' | 'cancel') {
  busy.value = true
  actionError.value = ''
  try {
    rollout.value = await api.rollouts[action](props.id)
    await load()
  } catch (e) {
    actionError.value = e instanceof ApiError ? e.message : 'Action failed.'
  } finally {
    busy.value = false
    confirming.value = null
  }
}

const canCancel = computed(
  () => !!rollout.value && ['pending', 'in_progress', 'paused', 'halted'].includes(rollout.value.status),
)
const question = computed(() => {
  const r = rollout.value
  if (!r) return { title: '', text: '' }
  switch (confirming.value) {
    case 'start':
      return {
        title: 'Start this rollout?',
        text: `${deviceTotal(r)} devices will install ${r.version} and restart, stage by stage.`,
      }
    case 'resume':
      return {
        title: 'Resume this rollout?',
        text:
          r.status === 'halted'
            ? `It was halted: ${r.halt_reason}. Resuming accepts the failures so far and sends the update to more devices.`
            : 'The update goes out to more devices.',
      }
    default:
      return {
        title: 'Cancel this rollout?',
        text: 'No more devices get the update. Devices that already received it carry on. This cannot be undone.',
      }
  }
})
</script>

<template>
  <div>
    <RouterLink to="/updates" class="text-sm text-muted-foreground hover:text-foreground"
      >&larr; Updates</RouterLink
    >
    <p v-if="loadError" class="mt-4 text-sm text-danger">{{ loadError }}</p>
    <p v-else-if="!rollout" class="mt-4 text-sm text-muted-foreground">Loading…</p>
    <template v-if="rollout">
      <div class="mt-2 mb-6 flex flex-wrap items-center gap-3">
        <h1 class="text-xl font-semibold">{{ rollout.version }} for {{ rollout.board }}</h1>
        <Badge :tone="statusTone(rollout.status)">{{
          rollout.status === 'pending' ? 'not started' : words(rollout.status)
        }}</Badge>
        <div class="ml-auto flex gap-2">
          <Button
            v-if="rollout.status === 'pending' && auth.hasRole('admin')"
            size="sm"
            :disabled="busy"
            @click="confirming = 'start'"
            >Start</Button
          >
          <Button
            v-if="rollout.status === 'in_progress' && auth.hasRole('operator')"
            size="sm"
            variant="secondary"
            :disabled="busy"
            @click="act('pause')"
            >Pause</Button
          >
          <Button
            v-if="['paused', 'halted'].includes(rollout.status) && auth.hasRole('admin')"
            size="sm"
            :disabled="busy"
            @click="confirming = 'resume'"
            >Resume</Button
          >
          <Button
            v-if="canCancel && auth.hasRole('admin')"
            size="sm"
            variant="destructive"
            :disabled="busy"
            @click="confirming = 'cancel'"
            >Cancel rollout</Button
          >
        </div>
      </div>
      <p v-if="actionError" class="mb-4 text-sm text-danger">{{ actionError }}</p>
      <p v-if="rollout.halt_reason" class="mb-4 text-sm text-danger">Stopped: {{ rollout.halt_reason }}.</p>

      <Card class="grid grid-cols-2 gap-4 p-6 text-sm sm:grid-cols-3">
        <div>
          <div class="text-muted-foreground">Target</div>
          <div class="mt-1">{{ targetLabel(rollout) }} ({{ deviceTotal(rollout) }})</div>
        </div>
        <div>
          <div class="text-muted-foreground">Halts after</div>
          <div class="mt-1">{{ rollout.max_failures }} failed</div>
        </div>
        <div>
          <div class="text-muted-foreground">Device timeout</div>
          <div class="mt-1">{{ rollout.device_timeout_min }} minutes</div>
        </div>
        <div>
          <div class="text-muted-foreground">Stages</div>
          <ol class="mt-1">
            <li
              v-for="(s, i) in rollout.stages"
              :key="i"
              :class="i === rollout.current_stage ? 'font-medium' : 'text-muted-foreground'"
            >
              {{ i + 1 }}. {{ stageLabel(s) }}
            </li>
          </ol>
        </div>
        <div>
          <div class="text-muted-foreground">Started</div>
          <div class="mt-1">{{ formatTime(rollout.started_at) }}</div>
        </div>
        <div>
          <div class="text-muted-foreground">Ended</div>
          <div class="mt-1">{{ formatTime(rollout.completed_at) }}</div>
        </div>
      </Card>

      <h2 class="mt-6 mb-2 text-sm font-semibold">Devices</h2>
      <p v-if="deviceCount > devices.length" class="mb-2 text-sm text-muted-foreground">
        Showing the first {{ devices.length }} of {{ deviceCount }}.
      </p>
      <Table>
        <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
          <tr>
            <th class="px-4 py-2 font-medium">Device</th>
            <th class="px-4 py-2 font-medium">Stage</th>
            <th class="px-4 py-2 font-medium">Status</th>
            <th class="px-4 py-2 font-medium">Progress</th>
            <th class="px-4 py-2 font-medium">Runs</th>
            <th class="px-4 py-2 font-medium">Last report</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="d in devices" :key="d.device_id" class="border-b border-border last:border-0 align-top">
            <td class="px-4 py-2">
              <RouterLink :to="{ name: 'device-detail', params: { id: d.device_id } }" class="font-medium">{{
                d.device_name
              }}</RouterLink>
            </td>
            <td class="px-4 py-2 text-muted-foreground">{{ d.stage + 1 }}</td>
            <td class="px-4 py-2">
              <Badge :tone="statusTone(d.status)">{{
                d.status === 'pending' && d.stage <= rollout.current_stage && !d.online
                  ? 'waiting, offline'
                  : d.status === 'pending'
                    ? 'waiting'
                    : d.status
              }}</Badge>
              <p
                v-if="d.error"
                class="mt-1 text-xs"
                :class="d.status === 'failed' ? 'text-danger' : 'text-muted-foreground'"
              >
                {{ d.error }}
              </p>
            </td>
            <td class="px-4 py-2 text-muted-foreground">
              {{ d.phase ? words(d.phase) : '—' }}
              <template v-if="d.status === 'applying' && d.percent"> {{ d.percent }}%</template>
              <p v-if="d.detail && d.detail !== d.error" class="text-xs">{{ d.detail }}</p>
            </td>
            <td class="px-4 py-2 text-muted-foreground">{{ d.running_version || '—' }}</td>
            <td class="px-4 py-2 text-muted-foreground">{{ formatTime(d.progress_at) }}</td>
          </tr>
        </tbody>
      </Table>
    </template>

    <Dialog :open="confirming !== null" @update:open="(v) => !v && (confirming = null)">
      <h2 class="text-base font-semibold">{{ question.title }}</h2>
      <p class="mt-2 text-sm text-muted-foreground">{{ question.text }}</p>
      <div class="mt-4 flex justify-end gap-2">
        <Button variant="secondary" @click="confirming = null">Go back</Button>
        <Button
          :variant="confirming === 'cancel' ? 'destructive' : 'primary'"
          :disabled="busy"
          @click="confirming && act(confirming)"
          >{{
            confirming === 'start' ? 'Start' : confirming === 'resume' ? 'Resume' : 'Cancel rollout'
          }}</Button
        >
      </div>
    </Dialog>
  </div>
</template>
