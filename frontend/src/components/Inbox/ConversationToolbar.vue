<template>
  <!-- The contact and issue implementations supply scoped behavior, never
       different toolbar layouts. Empty capabilities consume no space. -->
  <slot name="presence" />
  <slot name="calling" />
  <slot name="search" />
  <slot name="activity" />
  <slot name="actions" />
  <slot name="followup" />
  <slot name="labels" />
  <slot name="assistant" />
  <slot name="flow" />
  <slot name="status" />
  <slot name="more" />
  <slot name="details" />
  <slot name="refresh" />
</template>
