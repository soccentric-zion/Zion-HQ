<script setup lang="ts">
import Tabs from '@/components/ui/Tabs.vue'
import TabsContent from '@/components/ui/TabsContent.vue'
import TabsList from '@/components/ui/TabsList.vue'
import TabsTrigger from '@/components/ui/TabsTrigger.vue'
import ArtifactsPanel from '@/components/updates/ArtifactsPanel.vue'
import RolloutsPanel from '@/components/updates/RolloutsPanel.vue'
</script>

<template>
  <div>
    <h1 class="mb-6 text-xl font-semibold">Updates</h1>
    <Tabs default-value="rollouts">
      <TabsList>
        <TabsTrigger value="rollouts">Rollouts</TabsTrigger>
        <TabsTrigger value="artifacts">Artifacts</TabsTrigger>
      </TabsList>
      <TabsContent value="rollouts"><RolloutsPanel /></TabsContent>
      <TabsContent value="artifacts"><ArtifactsPanel /></TabsContent>
    </Tabs>
  </div>
</template>
