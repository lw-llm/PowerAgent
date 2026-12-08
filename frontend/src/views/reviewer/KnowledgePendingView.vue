<template>
  <div class="knowledge-pending pa-page">
    <PageHeader
      eyebrow="REVIEW / KNOWLEDGE"
      title="规范缺口，登记在这里"
      description="校审过程中发现规范库缺失条目时，在这里登记与补充，供后续问答和校审复用。"
    >
      <span class="pa-pill">知识库</span>
      <span class="pa-pill">待补充</span>
    </PageHeader>

    <el-card class="pending-card">
      <template #header><span>待补充条目</span></template>
      <EmptyState
        title="功能开发中"
        description="规范条目登记与审核流程正在接入，上线后可在这里补充缺失条文。"
      />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import PageHeader from '@/components/layout/PageHeader.vue'
import EmptyState from '@/components/layout/EmptyState.vue'
</script>

<style scoped>
.knowledge-pending {
  max-width: 1180px;
}
</style>
