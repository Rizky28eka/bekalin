import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import App from './App.vue'

test('menampilkan judul panel admin', () => {
  const wrapper = mount(App)
  expect(wrapper.find('h1').text()).toBe('Bekalin Admin')
})
