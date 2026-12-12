from velora import Document, get_list, throw

class Region(Document):
    def validate(self):
        self.region_name = (self.region_name or "").strip()
        self.region_code = (self.region_code or "").strip().upper() or None
        if not self.region_name:
            throw("Region Name is required.")
        if not self.is_group and not self.region_code:
            throw("Region Code is required on leaf Regions because it drives facility numbering.")
        if self.region_code and not self.region_code.replace("-", "").isalnum():
            throw("Region Code may contain letters, numbers and hyphens only.")
        if self.country_code:
            self.country_code = self.country_code.strip().upper()
            if len(self.country_code) != 2 or not self.country_code.isalpha():
                throw("Country Code must be ISO 3166-1 alpha-2.")
        if self.parent_region and self.parent_region == self.name:
            throw("A Region cannot be its own parent.")
        parent = None
        if self.parent_region:
            parent = get_list("Region", filters={"name": self.parent_region}, fields=["name", "parent_region", "is_group", "disabled"], limit=1, ignore_permissions=True)
            if not parent or parent[0].get("disabled"):
                throw("The Parent Region is unavailable or disabled.")
            if not parent[0].get("is_group"):
                throw("Parent Region must be a group Region.")
        if self.name and self.parent_region:
            cursor = self.parent_region
            visited = set()
            for _ in range(100):
                if cursor == self.name:
                    throw("Region hierarchy cannot contain a cycle.")
                if cursor in visited:
                    throw("Existing Region hierarchy contains a cycle; correct it before saving.")
                visited.add(cursor)
                rows = get_list("Region", filters={"name": cursor}, fields=["parent_region"], limit=1, ignore_permissions=True)
                if not rows or not rows[0].get("parent_region"):
                    break
                cursor = rows[0]["parent_region"]
            else:
                throw("Region hierarchy exceeds 100 levels.")
        if self.is_group and self.region_code:
            throw("Group Regions should not carry a facility numbering Region Code.")
        if not self.is_group and self.name:
            children = get_list("Region", filters={"parent_region": self.name}, fields=["name"], limit=1, ignore_permissions=True)
            if children:
                throw("A Region with child Regions cannot be changed to a leaf Region.")

    def before_delete(self):
        for dt in ("Fuel Station", "Depot", "LPG Plant"):
            linked = get_list(dt, filters={"region": self.name}, fields=["name"], limit=1, ignore_permissions=True)
            if linked:
                throw(f"Cannot delete Region: a {dt} is still linked to it.")
        children = get_list("Region", filters={"parent_region": self.name}, fields=["name"], limit=1, ignore_permissions=True)
        if children:
            throw("Cannot delete a Region that has child Regions.")
