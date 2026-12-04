<tag-badge>
    <span class="comp-tag { opts.size || 'normal' }" style="{ get_category_style() }" title="{ get_category_name() }">
        { get_tag_name() }
    </span>

    <script>
        var self = this

        self.get_tag = function () {
            if (self.opts.tag && typeof self.opts.tag === 'object') {
                return self.opts.tag
            }
            return {
                name: self.opts.name || self.opts.tag || '',
                category: self.opts.category || '',
                color: self.opts.color
            }
        }

        self.get_tag_name = function () {
            var tag = self.get_tag()
            return typeof tag === 'string' ? tag : (tag.name || '')
        }

        self.get_category_name = function () {
            var tag = self.get_tag()
            if (typeof tag.category_name === 'string') {
                return tag.category_name
            }
            if (typeof tag.category === 'string' && isNaN(tag.category)) {
                return tag.category
            }
            return ''
        }

        self.get_category_style = function () {
            return '--tag-color: ' + self.get_tag().color + ';'
        }
    </script>

</tag-badge>
