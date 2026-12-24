<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { api, ApiError } from '@/lib/api'
import { formatBytes } from '@/lib/format'
import type { Backup, Device } from '@/lib/types'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Dialog from '@/components/ui/Dialog.vue'
import Input from '@/components/ui/Input.vue'
import Table from '@/components/ui/Table.vue'

const props = defineProps<{ device: Device }>()
const emit = defineEmits<{ updated: [Device] }>()
const auth = useAuthStore()

const backups = ref<Backup[]>([])
const busy = ref(false)
const message = ref('')
const confirmKind = ref<'reset' | 'disable' | 'restore' | 'repair' | null>(null)
const confirmName = ref('')
const restoreId = ref('')
const pairingToken = ref('')

async function loadBackups() {
  try {
    const res = await api.backups.list(props.device.id)
    backups.value = res.items
  } catch {
    message.value = 'Could not load backups.'
  }
}

async function takeBackup() {
  busy.value = true
  try {
    await api.backups.takeNow(props.device.id)
    message.value = 'Backup requested. It is listed here once the device uploads it.'
    await loadBackups()
  } catch (e) {
    message.value = e instanceof ApiError ? e.message : 'Backup request failed.'
  } finally {
    busy.value = false
  }
}

const confirmReady = computed(
  () =>
    confirmKind.value === 'disable' ||
    confirmKind.value === 'repair' ||
    confirmName.value === props.device.name,
)

function ask(kind: 'reset' | 'disable' | 'restore' | 'repair', backupId = '') {
  confirmName.value = ''
  restoreId.value = backupId
  confirmKind.value = kind
}

async function confirmAction() {
  if (!confirmKind.value || !confirmReady.value) return
  busy.value = true
  try {
    if (confirmKind.value === 'reset') {
      await api.devices.factoryReset(props.device.id, confirmName.value)
      message.value = 'Factory reset requested. See Commands for its result.'
    } else if (confirmKind.value === 'restore') {
      await api.backups.restore(props.device.id, restoreId.value, confirmName.value)
      message.value = 'Restore requested. See Commands for its result.'
    } else if (confirmKind.value === 'repair') {
      const res = await api.devices.rotateCredential(props.device.id)
      pairingToken.value = res.pairing_token ?? ''
      emit('updated', res.device)
    } else {
      emit('updated', await api.devices.disable(props.device.id))
      message.value = 'Device disabled.'
    }
  } catch (e) {
    message.value = e instanceof ApiError ? e.message : 'Action failed.'
  } finally {
    busy.value = false
    confirmKind.value = null
  }
}

async function enable() {
  busy.value = true
  try {
    emit('updated', await api.devices.enable(props.device.id))
    message.value = 'Device enabled.'
  } catch (e) {
    message.value = e instanceof ApiError ? e.message : 'Action failed.'
  } finally {
    busy.value = false
  }
}

watch(() => props.device.id, loadBackups)
onMounted(loadBackups)
</script>

<template>
  <div class="space-y-6">
    <p v-if="message" class="text-sm text-muted-foreground">{{ message }}</p>

    <Card class="p-4">
      <div class="flex items-center justify-between">
        <div>
          <h3 class="text-sm font-semibold">Backup &amp; restore</h3>
          <p class="text-sm text-muted-foreground">Trigger an on-demand backup, or restore a prior one.</p>
        </div>
        <Button v-if="auth.hasRole('operator')" size="sm" :disabled="busy" @click="takeBackup"
          >Take backup now</Button
        >
      </div>
      <Table v-if="backups.length" class="mt-4">
        <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
          <tr>
            <th class="px-4 py-2 font-medium">Created</th>
            <th class="px-4 py-2 font-medium">Size</th>
            <th class="px-4 py-2 font-medium">Restored</th>
            <th class="px-4 py-2 font-medium"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="b in backups" :key="b.id" class="border-b border-border last:border-0">
            <td class="px-4 py-2">{{ new Date(b.created_at).toLocaleString() }}</td>
            <td class="px-4 py-2 text-muted-foreground">{{ formatBytes(b.size_bytes) }}</td>
            <td class="px-4 py-2 text-muted-foreground">
              {{ b.restored_at ? new Date(b.restored_at).toLocaleString() : '—' }}
            </td>
            <td class="px-4 py-2 text-right">
              <Button v-if="auth.hasRole('admin')" size="sm" variant="secondary" :disabled="busy" @click="ask('restore', b.id)"
                >Restore</Button
              >
            </td>
          </tr>
        </tbody>
      </Table>
    </Card>

    <Card v-if="auth.hasRole('admin')" class="p-4">
      <h3 class="text-sm font-semibold">Danger zone</h3>
      <p class="mt-1 text-sm text-muted-foreground">
        These actions are logged to the audit log and cannot all be undone by HQ.
      </p>
      <div class="mt-3 flex gap-2">
        <Button variant="destructive" size="sm" @click="ask('reset')">Factory reset</Button>
        <Button variant="secondary" size="sm" @click="ask('repair')">New pairing token</Button>
        <Button
          v-if="device.pairing_state === 'disabled'"
          variant="secondary"
          size="sm"
          :disabled="busy"
          @click="enable"
          >Enable device</Button
        >
        <Button
          v-else
          variant="destructive"
          size="sm"
          :disabled="device.pairing_state !== 'authorized'"
          @click="ask('disable')"
          >Disable device</Button
        >
      </div>
      <Badge v-if="device.pairing_state === 'disabled'" tone="danger" class="mt-3">Currently disabled</Badge>
    </Card>

    <Dialog :open="pairingToken !== ''" @update:open="(v) => !v && (pairingToken = '')">
      <h2 class="text-base font-semibold">Pairing token</h2>
      <p class="mt-1 text-sm text-muted-foreground">
        Enter this into the device's WebConfig HQ section. It will not be shown again.
      </p>
      <code class="mt-3 block break-all rounded-md bg-surface-muted p-3 text-sm">{{ pairingToken }}</code>
      <Button class="mt-4 w-full" @click="pairingToken = ''">Done</Button>
    </Dialog>

    <Dialog :open="confirmKind !== null" @update:open="(v) => !v && (confirmKind = null)">
      <template #default>
        <h2 class="text-base font-semibold">
          {{
            confirmKind === 'reset'
              ? 'Factory reset this device?'
              : confirmKind === 'restore'
                ? 'Restore this backup?'
                : confirmKind === 'repair'
                  ? 'Pair this device again?'
                : 'Disable this device?'
          }}
        </h2>
        <p class="mt-2 text-sm text-muted-foreground">
          {{
            confirmKind === 'reset'
              ? 'The device will wipe local state and require re-pairing.'
              : confirmKind === 'restore'
                ? 'The backup replaces the current settings on the device.'
                : confirmKind === 'repair'
                  ? 'The current credential stops working now. The device stays offline until the new pairing token is entered on it.'
                : 'HQ will refuse this device\'s connection immediately, even with a valid credential.'
          }}
        </p>
        <template v-if="confirmKind === 'reset' || confirmKind === 'restore'">
          <p class="mt-3 text-sm">
            Type <strong>{{ device.name }}</strong> to confirm.
          </p>
          <Input v-model="confirmName" class="mt-2" aria-label="Device name" />
        </template>
        <div class="mt-4 flex justify-end gap-2">
          <Button variant="secondary" @click="confirmKind = null">Cancel</Button>
          <Button variant="destructive" :disabled="busy || !confirmReady" @click="confirmAction">Confirm</Button>
        </div>
      </template>
    </Dialog>
  </div>
</template>
